import asyncio
import json
import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from hmac import digest
from ipaddress import IPv4Address, IPv6Address, ip_address, ip_network
from math import ceil
from threading import BoundedSemaphore

from fastapi import Request
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError
from starlette.requests import ClientDisconnect

from app.core.auth_config import AuthConfig
from app.core.auth_http import auth_error
from app.db.auth_models import LoginRateEvent, LoginRateState
from app.modules.authentication.credentials import (
    CredentialServiceError,
    CredentialValidationError,
    normalize_email,
)

_WINDOW = timedelta(minutes=15)
_LIMITS = {"SOURCE": 60, "PAIR": 5}
_STATE = LoginRateState.__table__
_EVENT = LoginRateEvent.__table__
_LOG = logging.getLogger(__name__)


class LoginRejection(Exception):
    def __init__(self, code: str, *, retry_after: int | None = None) -> None:
        self.code = code
        self.retry_after = retry_after
        super().__init__(code)


def _address(value: str) -> IPv4Address | IPv6Address:
    if "%" in value:
        raise ValueError("Invalid IP address")
    address = ip_address(value)
    return (
        (address.ipv4_mapped or address)
        if isinstance(address, IPv6Address)
        else address
    )


def _source_group(address: IPv4Address | IPv6Address) -> str:
    return (
        str(ip_network((address, 64), strict=False))
        if isinstance(address, IPv6Address)
        else str(address)
    )


def login_source(request: Request, config: AuthConfig) -> str:
    """Use the socket peer, with forwarding interpreted only by this layer."""
    try:
        peer = _address(request.client.host if request.client else "")
    except ValueError:
        _LOG.warning("AUTH_LOGIN_INVALID_PEER")
        return "unknown-peer"
    trusted = {_address(str(address)) for address in config.trusted_proxy_ips}
    if peer in trusted:
        forwarded = request.headers.getlist("x-forwarded-for")
        if len(forwarded) == 1:
            try:
                address = _address(forwarded[0].strip())
                if not address.is_unspecified and not address.is_multicast:
                    return _source_group(address)
            except ValueError:
                pass
        _LOG.warning("AUTH_LOGIN_INVALID_FORWARDED_SOURCE")
    return _source_group(peer)


def _key(
    config: AuthConfig, scope: str, source: str, email: str | None = None
) -> bytes:
    payload = json.dumps(
        [scope, source, email], ensure_ascii=True, separators=(",", ":")
    )
    return digest(config.rate_hmac_key, payload.encode("ascii"), "sha256")


def _selector(table, scope: str, key: bytes):
    return (table.c.scope == scope) & (table.c.key_digest == key)


def _database_now(connection: Connection) -> datetime:
    return connection.scalar(select(func.clock_timestamp()))


def _retry_after(now: datetime, *deadlines: datetime | None) -> LoginRejection | None:
    remaining = max(
        (
            ceil((deadline - now).total_seconds())
            for deadline in deadlines
            if deadline is not None
        ),
        default=0,
    )
    return (
        LoginRejection("LOGIN_RATE_LIMITED", retry_after=remaining)
        if remaining > 0
        else None
    )


@contextmanager
def _slot(semaphore: BoundedSemaphore) -> Iterator[None]:
    if not semaphore.acquire(blocking=False):
        raise LoginRejection("SERVICE_UNAVAILABLE")
    try:
        yield
    finally:
        semaphore.release()


class LoginLimiter:
    """One instance per worker, with per-worker shares of the instance budgets."""

    def __init__(
        self,
        engine: Engine,
        config: AuthConfig,
        *,
        clock: Callable[[Connection], datetime] = _database_now,
    ) -> None:
        self.engine = engine
        self.config = config
        self.clock = clock
        self._login_slots = BoundedSemaphore(config.login_slots_per_worker)
        self._verify_slots = BoundedSemaphore(config.verifier_slots_per_worker)

    def verifier(self):
        return _slot(self._verify_slots)

    @contextmanager
    def _transaction(self) -> Iterator[Connection]:
        with self.engine.begin() as connection:
            connection.execute(
                text("SELECT set_config('lock_timeout', :timeout, true)"),
                {"timeout": f"{self.config.lock_timeout_ms}ms"},
            )
            yield connection

    def _lock_state(self, connection: Connection, scope: str, key: bytes):
        return (
            connection.execute(
                insert(_STATE)
                .values(
                    scope=scope,
                    key_digest=key,
                    cleanup_after=func.clock_timestamp() + _WINDOW,
                )
                .on_conflict_do_update(
                    index_elements=[_STATE.c.scope, _STATE.c.key_digest],
                    set_={"cleanup_after": _STATE.c.cleanup_after},
                )
                .returning(_STATE.c.blocked_until),
            )
            .one()
            .blocked_until
        )

    def _record(
        self,
        connection: Connection,
        scope: str,
        key: bytes,
        now: datetime,
        previous_block: datetime | None,
    ) -> None:
        events = _selector(_EVENT, scope, key)
        old_events = (
            events
            if previous_block is not None
            else events & (_EVENT.c.occurred_at <= now - _WINDOW)
        )
        connection.execute(delete(_EVENT).where(old_events))
        connection.execute(
            _EVENT.insert().values(scope=scope, key_digest=key, occurred_at=now)
        )
        count = connection.scalar(
            select(func.count()).select_from(_EVENT).where(events)
        )
        connection.execute(
            update(_STATE)
            .where(_selector(_STATE, scope, key))
            .values(
                cleanup_after=now + _WINDOW,
                blocked_until=now + _WINDOW if count >= _LIMITS[scope] else None,
            )
        )

    def _admit_source(self, source_key: bytes, pair_key: bytes | None) -> None:
        with self._transaction() as connection:
            blocked_until = self._lock_state(connection, "SOURCE", source_key)
            now = self.clock(connection)
            if blocked_until is not None and blocked_until > now:
                pair_block = (
                    connection.scalar(
                        select(_STATE.c.blocked_until).where(
                            _selector(_STATE, "PAIR", pair_key),
                        )
                    )
                    if pair_key is not None
                    else None
                )
                raise _retry_after(now, blocked_until, pair_block)
            self._record(connection, "SOURCE", source_key, now, blocked_until)

    def authenticate[T](
        self,
        source: str,
        email: str,
        password: str,
        verify: Callable[[Connection, str, str], T | None],
    ) -> T:
        """Count an admitted login and run the caller's verifier in the PAIR transaction."""
        try:
            normalized = normalize_email(email) if len(email) <= 320 else None
        except CredentialValidationError:
            normalized = None
        pair_key = (
            _key(self.config, "PAIR", source, normalized)
            if normalized is not None
            else None
        )
        try:
            self._admit_source(_key(self.config, "SOURCE", source), pair_key)
            if pair_key is None or normalized is None:
                raise LoginRejection("VALIDATION_ERROR")
            # SOURCE is committed. A saturated verifier never checks out a PAIR connection.
            with self.verifier(), self._transaction() as connection:
                blocked_until = self._lock_state(connection, "PAIR", pair_key)
                now = self.clock(connection)
                refusal = _retry_after(now, blocked_until)
                if refusal is not None:
                    raise refusal
                result = verify(connection, normalized, password)
                if result is None:
                    self._record(connection, "PAIR", pair_key, now, blocked_until)
                else:
                    connection.execute(
                        delete(_STATE).where(_selector(_STATE, "PAIR", pair_key))
                    )
            # A failed password attempt is counted before sending the generic error.
            if result is None:
                raise LoginRejection("INVALID_CREDENTIALS")
            return result
        except (SQLAlchemyError, CredentialServiceError):
            raise LoginRejection("SERVICE_UNAVAILABLE") from None

    async def handle_login[T](
        self,
        request: Request,
        verify: Callable[[Connection, str, str], T | None],
        *,
        on_rate_limited: Callable[[], None] | None = None,
    ):
        """Apply admission before body reads and keep slots until worker completion."""
        try:
            with _slot(self._login_slots):
                email, password = await _read_login_body(request, self.config)
                source = login_source(request, self.config)
                # Shield the worker and its admission lease from disconnect and cancellation.
                return await self._run_admitted(
                    source, email, password, verify, on_rate_limited
                )
        except LoginRejection as rejection:
            return auth_error(rejection.code, retry_after=rejection.retry_after)

    async def _run_admitted[T](
        self,
        source: str,
        email: str,
        password: str,
        verify: Callable[[Connection, str, str], T | None],
        on_rate_limited: Callable[[], None] | None,
    ) -> T:
        def run() -> T:
            try:
                return self.authenticate(source, email, password, verify)
            except LoginRejection as rejection:
                if (
                    rejection.code == "LOGIN_RATE_LIMITED"
                    and on_rate_limited is not None
                ):
                    on_rate_limited()
                raise

        task = asyncio.create_task(asyncio.to_thread(run))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            while not task.done():
                try:
                    await asyncio.shield(task)
                except asyncio.CancelledError:
                    continue
                except Exception:
                    break
            if not task.cancelled():
                task.exception()
            raise


async def _read_login_body(request: Request, config: AuthConfig) -> tuple[str, str]:
    media_types = request.headers.getlist("content-type")
    if (
        len(media_types) != 1
        or media_types[0].partition(";")[0].strip().lower() != "application/json"
    ):
        raise LoginRejection("VALIDATION_ERROR")
    lengths = request.headers.getlist("content-length")
    if lengths:
        value = lengths[0]
        if len(lengths) != 1 or not value.isascii() or not value.isdecimal():
            raise LoginRejection("VALIDATION_ERROR")
        significant = value.lstrip("0") or "0"
        if len(significant) > 10 or int(significant) > config.login_body_bytes:
            raise LoginRejection("LOGIN_BODY_TOO_LARGE")
    body = bytearray()
    try:
        async with asyncio.timeout(config.body_timeout_ms / 1000):
            async for chunk in request.stream():
                if len(body) + len(chunk) > config.login_body_bytes:
                    raise LoginRejection("LOGIN_BODY_TOO_LARGE")
                body.extend(chunk)
    except (TimeoutError, ClientDisconnect):
        raise LoginRejection("SERVICE_UNAVAILABLE") from None
    try:
        payload = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError):
        raise LoginRejection("VALIDATION_ERROR") from None
    if (
        not isinstance(payload, dict)
        or payload.keys() != {"email", "password"}
        or not isinstance(payload["email"], str)
        or not isinstance(payload["password"], str)
        or len(payload["password"]) > 128
    ):
        raise LoginRejection("VALIDATION_ERROR")
    return payload["email"], payload["password"]
