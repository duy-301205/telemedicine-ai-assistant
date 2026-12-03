from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import func, select, tuple_, update
from sqlalchemy.engine import Connection, Engine, RowMapping
from sqlalchemy.exc import SQLAlchemyError

from app.core.auth_config import AuthConfig
from app.db.auth_models import AuthenticationSession, RefreshToken, User
from app.modules.audit.service import AuditWriteError, warn_audit_failure, write_audit
from app.modules.authentication.access_tokens import (
    AccessIdentity,
    IssuedAccessToken,
    issue_access_token,
)
from app.modules.authentication.refresh_tokens import new_refresh_secret, refresh_digest

IDLE_TTL = timedelta(minutes=30)
ABSOLUTE_TTL = timedelta(hours=8)
_USER = User.__table__
_SESSION = AuthenticationSession.__table__
_REFRESH = RefreshToken.__table__


class SessionError(RuntimeError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class SessionCredentials:
    session_id: UUID
    access: IssuedAccessToken
    refresh_token: str = field(repr=False)
    absolute_expires_at: datetime
    must_change_password: bool


def _database_clock(connection: Connection) -> datetime:
    return connection.scalar(select(func.clock_timestamp()))


def session_is_live(session: RowMapping, now: datetime) -> bool:
    return session.revoked_at is None and now < min(
        session.last_activity_at + IDLE_TTL,
        session.absolute_expires_at,
    )


def _lock_users(connection: Connection, user_ids: set[UUID]) -> dict:
    rows = connection.execute(
        select(_USER)
        .where(_USER.c.id.in_(user_ids))
        .order_by(_USER.c.id)
        .with_for_update(),
    ).mappings()
    return {row.id: row for row in rows}


def _lock_sessions(connection: Connection, criterion) -> dict:
    rows = connection.execute(
        select(_SESSION).where(criterion).order_by(_SESSION.c.id).with_for_update(),
    ).mappings()
    return {row.id: row for row in rows}


def revoke_user_sessions(
    connection: Connection,
    user_id: UUID,
    *,
    reason: Literal[
        "PASSWORD_CHANGED", "PASSWORD_RESET", "ROLE_CHANGED", "USER_LOCKED"
    ],
    clock: Callable[[Connection], datetime] = _database_clock,
) -> int:
    """Revoke within the caller's user mutation and audit transaction."""
    if not connection.in_transaction():
        raise SessionError("SERVICE_UNAVAILABLE")
    _lock_users(connection, {user_id})
    sessions = _lock_sessions(
        connection,
        (_SESSION.c.user_id == user_id) & _SESSION.c.revoked_at.is_(None),
    )
    if sessions:
        now = clock(connection)
        connection.execute(
            update(_SESSION)
            .where(_SESSION.c.id.in_(sessions))
            .values(
                revoked_at=now,
                revocation_reason=reason,
            )
        )
    return len(sessions)


class SessionService:
    def __init__(
        self,
        engine: Engine,
        config: AuthConfig,
        *,
        clock: Callable[[Connection], datetime] = _database_clock,
    ) -> None:
        self.engine = engine
        self.config = config
        self.clock = clock

    def _issue(
        self,
        connection: Connection,
        user: RowMapping,
        session_id: UUID,
        absolute: datetime,
        now: datetime,
    ) -> SessionCredentials:
        refresh = new_refresh_secret()
        connection.execute(
            _REFRESH.insert().values(
                token_digest=refresh.digest,
                session_id=session_id,
                issued_at=now,
            )
        )
        access = issue_access_token(
            self.config,
            user_id=user.id,
            session_id=session_id,
            now=now,
            absolute_expires_at=absolute,
        )
        return SessionCredentials(
            session_id, access, refresh.value, absolute, user.must_change_password
        )

    def open_session(
        self, connection: Connection, *, user_id: UUID, verified_password_hash: str
    ) -> SessionCredentials:
        """Create a login grant inside PAIR; the caller publishes it only after commit."""
        if not connection.in_transaction():
            raise SessionError("SERVICE_UNAVAILABLE")
        user = _lock_users(connection, {user_id}).get(user_id)
        if (
            user is None
            or user.status != "ACTIVE"
            or user.password_hash != verified_password_hash
        ):
            raise SessionError("INVALID_CREDENTIALS")
        now = self.clock(connection)
        session_id, absolute = uuid4(), now + ABSOLUTE_TTL
        connection.execute(
            _SESSION.insert().values(
                id=session_id,
                user_id=user_id,
                created_at=now,
                last_activity_at=now,
                absolute_expires_at=absolute,
            )
        )
        issued = self._issue(connection, user, session_id, absolute, now)
        write_audit(
            connection,
            action="LOGIN",
            outcome="SUCCESS",
            occurred_at=now,
            actor_user_id=user_id,
            target_user_id=user_id,
        )
        return issued

    def record_user_activity(
        self, connection: Connection, identity: AccessIdentity
    ) -> None:
        """Record a successful protected user action in the caller's transaction."""
        if not connection.in_transaction():
            raise SessionError("SERVICE_UNAVAILABLE")
        user = _lock_users(connection, {identity.user_id}).get(identity.user_id)
        session = _lock_sessions(
            connection,
            (_SESSION.c.id == identity.session_id)
            & (_SESSION.c.user_id == identity.user_id),
        ).get(identity.session_id)
        now = self.clock(connection)
        if (
            user is None
            or user.status != "ACTIVE"
            or session is None
            or session.user_id != identity.user_id
            or not session_is_live(session, now)
        ):
            raise SessionError("SESSION_UNAVAILABLE")
        if now > session.last_activity_at:
            connection.execute(
                update(_SESSION)
                .where(_SESSION.c.id == session.id)
                .values(
                    last_activity_at=now,
                )
            )

    def refresh(
        self, token: str | None, *, expected_session: UUID | None = None
    ) -> SessionCredentials:
        digest = refresh_digest(token)
        if digest is None:
            raise SessionError("SESSION_UNAVAILABLE")
        result = None
        audit_failed = False
        try:
            with self.engine.begin() as connection:
                locked = _lock_credentials(connection, digest, None)
                now = self.clock(connection)
                candidate = _live_session(locked, locked.refresh_identity, now)
                if candidate is None or locked.refresh is None:
                    raise SessionError("SESSION_UNAVAILABLE")
                _require_context(expected_session, {candidate.id})
                if locked.refresh.consumed_at is not None:
                    audit_failed = _revoke(connection, candidate, now, "REFRESH_REUSE")
                else:
                    connection.execute(
                        update(_REFRESH)
                        .where(_REFRESH.c.token_digest == digest)
                        .values(
                            consumed_at=now,
                        )
                    )
                    result = self._issue(
                        connection,
                        locked.users[candidate.user_id],
                        candidate.id,
                        candidate.absolute_expires_at,
                        now,
                    )
                    write_audit(
                        connection,
                        action="REFRESH",
                        outcome="SUCCESS",
                        occurred_at=now,
                        actor_user_id=candidate.user_id,
                    )
        except (SQLAlchemyError, AuditWriteError):
            raise SessionError("SERVICE_UNAVAILABLE") from None
        if audit_failed:
            warn_audit_failure(action="SESSION_REVOKED", revocation_committed=True)
        if result is None:
            raise SessionError("SESSION_UNAVAILABLE")
        return result

    def logout(
        self,
        token: str | None,
        *,
        bearer: AccessIdentity | None = None,
        expected_session: UUID | None = None,
    ) -> None:
        """Only return after a confirmed revocation or confirmed idempotent logout."""
        digest = refresh_digest(token)
        audit_failed = False
        try:
            with self.engine.begin() as connection:
                locked = _lock_credentials(connection, digest, bearer)
                now = self.clock(connection)
                live_bearer = _live_session(locked, bearer, now)
                live_refresh = None
                if locked.refresh is not None and locked.refresh.consumed_at is None:
                    live_refresh = _live_session(locked, locked.refresh_identity, now)
                live = {
                    row.id: row
                    for row in (live_bearer, live_refresh)
                    if row is not None
                }
                _require_context(expected_session, set(live))
                if live:
                    audit_failed = _revoke(
                        connection, next(iter(live.values())), now, "LOGOUT"
                    )
        except (SQLAlchemyError, AuditWriteError):
            raise SessionError("SERVICE_UNAVAILABLE") from None
        if audit_failed:
            warn_audit_failure(action="LOGOUT", revocation_committed=True)


@dataclass(frozen=True, slots=True, repr=False)
class _LockedCredentials:
    users: dict
    sessions: dict
    refresh_identity: AccessIdentity | None
    refresh: RowMapping | None


def _lock_credentials(
    connection: Connection, digest: bytes | None, bearer: AccessIdentity | None
) -> _LockedCredentials:
    refresh_identity = None
    if digest is not None:
        reference = connection.execute(
            select(_SESSION.c.user_id, _SESSION.c.id)
            .join(_REFRESH, _REFRESH.c.session_id == _SESSION.c.id)
            .where(_REFRESH.c.token_digest == digest),
        ).one_or_none()
        if reference is not None:
            refresh_identity = AccessIdentity(reference.user_id, reference.id)
    identities = {
        identity for identity in (refresh_identity, bearer) if identity is not None
    }
    users = _lock_users(connection, {identity.user_id for identity in identities})
    sessions = _lock_sessions(
        connection,
        tuple_(_SESSION.c.user_id, _SESSION.c.id).in_(
            [
                (identity.user_id, identity.session_id)
                for identity in identities
                if identity.user_id in users
            ],
        ),
    )
    refresh = None
    if refresh_identity is not None:
        refresh = (
            connection.execute(
                select(_REFRESH)
                .where(
                    _REFRESH.c.token_digest == digest,
                    _REFRESH.c.session_id == refresh_identity.session_id,
                )
                .with_for_update(),
            )
            .mappings()
            .one_or_none()
        )
    return _LockedCredentials(users, sessions, refresh_identity, refresh)


def _live_session(
    locked: _LockedCredentials, identity: AccessIdentity | None, now: datetime
) -> RowMapping | None:
    if identity is None:
        return None
    session, user = (
        locked.sessions.get(identity.session_id),
        locked.users.get(identity.user_id),
    )
    if (
        session is None
        or user is None
        or session.user_id != user.id
        or user.status != "ACTIVE"
        or not session_is_live(session, now)
    ):
        return None
    return session


def _require_context(expected: UUID | None, ids: set[UUID]) -> None:
    if len(ids) > 1 or (ids and expected is not None and expected not in ids):
        raise SessionError("SESSION_CONTEXT_CHANGED")


def _revoke(
    connection: Connection,
    session: RowMapping,
    now: datetime,
    reason: Literal["LOGOUT", "REFRESH_REUSE"],
) -> bool:
    connection.execute(
        update(_SESSION)
        .where(_SESSION.c.id == session.id)
        .values(
            revoked_at=now,
            revocation_reason=reason,
        )
    )
    try:
        with connection.begin_nested():
            write_audit(
                connection,
                action="LOGOUT" if reason == "LOGOUT" else "SESSION_REVOKED",
                outcome="SUCCESS",
                occurred_at=now,
                actor_user_id=session.user_id,
                reason_code="REFRESH_REUSE" if reason == "REFRESH_REUSE" else None,
            )
    except AuditWriteError as error:
        if error.connection_invalidated or connection.invalidated:
            raise
        return True
    return False
