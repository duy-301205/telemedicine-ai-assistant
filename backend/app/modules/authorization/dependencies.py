from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from fastapi import HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import and_, or_, select, update
from sqlalchemy.engine import Connection, Engine, RowMapping
from sqlalchemy.exc import SQLAlchemyError

from app.core.auth_config import AuthConfig, AuthConfigurationError, load_auth_config
from app.db.auth_models import AuthenticationSession, RefreshToken, User
from app.modules.audit.service import AuditWriteError, warn_audit_failure, write_audit
from app.modules.authentication.access_tokens import (
    AccessIdentity,
    AccessTokenError,
    verify_access_token,
)
from app.modules.authentication.sessions import IDLE_TTL, session_is_live
from app.modules.users.admin_guard import (
    AdminGuardError,
    LockedAdminGuard,
    lock_admin_guard,
)

_BEARER = HTTPBearer(auto_error=False, scheme_name="BearerAuth", bearerFormat="JWT")
_USER = User.__table__
_SESSION = AuthenticationSession.__table__
_REFRESH = RefreshToken.__table__


class Role(StrEnum):
    ADMIN = "ADMIN"
    DOCTOR = "DOCTOR"
    STAFF = "STAFF"


class Permission(StrEnum):
    ACCOUNT = "account"
    CHANGE_PASSWORD = "change-password"
    ADMIN = "admin"


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: UUID
    session_id: UUID
    role: Role
    must_change_password: bool
    email: str
    display_name: str


@dataclass(frozen=True, slots=True, repr=False)
class AuthorizedMutation:
    connection: Connection
    actor: Principal
    admin_guard: LockedAdminGuard | None


class AuthorizationError(RuntimeError):
    def __init__(self, code: str, *, actor_user_id: UUID | None = None) -> None:
        self.code = code
        self.actor_user_id = actor_user_id
        super().__init__(code)

    def as_http_error(self) -> HTTPException:
        status = {
            "AUTHENTICATION_REQUIRED": 401,
            "ACCESS_DENIED": 403,
            "PASSWORD_CHANGE_REQUIRED": 403,
            "SERVICE_UNAVAILABLE": 503,
        }[self.code]
        return HTTPException(status, detail=self.code)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _evaluate(
    identity: AccessIdentity,
    user: RowMapping | None,
    session: RowMapping | None,
    permission: Permission,
    now: datetime,
) -> Principal:
    if (
        user is None
        or user.status != "ACTIVE"
        or session is None
        or session.user_id != identity.user_id
        or session.id != identity.session_id
        or not session_is_live(session, now)
    ):
        raise AuthorizationError("AUTHENTICATION_REQUIRED")
    try:
        role = Role(user.role)
    except ValueError:
        raise AuthorizationError("AUTHENTICATION_REQUIRED") from None
    if not isinstance(permission, Permission):
        raise AuthorizationError("ACCESS_DENIED", actor_user_id=identity.user_id)
    # Refresh and logout have their own credential rules in SessionService.
    if user.must_change_password and permission is not Permission.CHANGE_PASSWORD:
        raise AuthorizationError(
            "PASSWORD_CHANGE_REQUIRED", actor_user_id=identity.user_id
        )
    if permission is Permission.ADMIN and role is not Role.ADMIN:
        raise AuthorizationError("ACCESS_DENIED", actor_user_id=identity.user_id)
    return Principal(
        identity.user_id,
        session.id,
        role,
        user.must_change_password,
        user.email,
        user.display_name,
    )


class Authorization:
    def __init__(
        self,
        engine: Engine,
        config: AuthConfig,
        *,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self.engine = engine
        self.config = config
        self.clock = clock

    def _verify(self, token: str | None, now: datetime) -> AccessIdentity:
        if token is None:
            raise AuthorizationError("AUTHENTICATION_REQUIRED")
        try:
            return verify_access_token(self.config, token, now=now)
        except AccessTokenError:
            raise AuthorizationError("AUTHENTICATION_REQUIRED") from None

    def _audit_denial(self, error: AuthorizationError) -> None:
        if error.code == "SERVICE_UNAVAILABLE":
            return
        try:
            with self.engine.begin() as connection:
                write_audit(
                    connection,
                    action="ACCESS_DENIED",
                    outcome="DENIED",
                    occurred_at=self.clock(),
                    reason_code=error.code,
                    actor_kind="USER" if error.actor_user_id is not None else "SYSTEM",
                    actor_user_id=error.actor_user_id,
                )
        except (AuditWriteError, SQLAlchemyError):
            warn_audit_failure(action="ACCESS_DENIED")

    def require(self, token: str | None, permission: Permission) -> Principal:
        """Authorize a read from a single DB snapshot without extending idle."""
        try:
            identity = self._verify(token, self.clock())
            with self.engine.connect() as connection:
                linked = (
                    connection.execute(
                        select(
                            _USER.c.status,
                            _USER.c.role,
                            _USER.c.must_change_password,
                            _USER.c.email,
                            _USER.c.display_name,
                            *_SESSION.c,
                        )
                        .select_from(_USER)
                        .join(_SESSION, _SESSION.c.user_id == _USER.c.id)
                        .where(
                            _USER.c.id == identity.user_id,
                            _SESSION.c.id == identity.session_id,
                        ),
                    )
                    .mappings()
                    .one_or_none()
                )
                now = self.clock()
                self._verify(token, now)
                return _evaluate(identity, linked, linked, permission, now)
        except AuthorizationError as error:
            self._audit_denial(error)
            raise
        except SQLAlchemyError:
            raise AuthorizationError("SERVICE_UNAVAILABLE") from None

    @contextmanager
    def mutation(
        self,
        token: str | None,
        permission: Permission,
        *,
        target_user_ids: Iterable[UUID] = (),
        protect_active_admins: bool = False,
        lock_refresh_tokens: bool = False,
    ) -> Iterator[AuthorizedMutation]:
        """Own the write transaction and release locks only at commit or rollback."""
        preliminary = self.require(token, permission)
        identity = AccessIdentity(preliminary.user_id, preliminary.session_id)
        try:
            targets = set(target_user_ids)
            with self.engine.connect().execution_options(
                isolation_level="READ COMMITTED"
            ) as connection:
                with connection.begin():
                    guard = (
                        lock_admin_guard(connection) if protect_active_admins else None
                    )
                    users = (
                        connection.execute(
                            select(_USER)
                            .where(_USER.c.id.in_(targets | {identity.user_id}))
                            .order_by(_USER.c.id)
                            .with_for_update(),
                        )
                        .mappings()
                        .all()
                    )
                    actor = next(
                        (row for row in users if row.id == identity.user_id), None
                    )
                    # Fetch all matching rows so every target lock is acquired before yielding.
                    sessions = (
                        connection.execute(
                            select(_SESSION)
                            .where(
                                or_(
                                    and_(
                                        _SESSION.c.id == identity.session_id,
                                        _SESSION.c.user_id == identity.user_id,
                                    ),
                                    _SESSION.c.user_id.in_(targets),
                                )
                            )
                            .order_by(_SESSION.c.id)
                            .with_for_update(),
                        )
                        .mappings()
                        .all()
                    )
                    current = next(
                        (row for row in sessions if row.id == identity.session_id), None
                    )
                    if lock_refresh_tokens and sessions:
                        connection.execute(
                            select(_REFRESH.c.token_digest)
                            .where(
                                _REFRESH.c.session_id.in_([row.id for row in sessions])
                            )
                            .order_by(_REFRESH.c.session_id, _REFRESH.c.token_digest)
                            .with_for_update(),
                        ).all()
                    now = self.clock()
                    self._verify(token, now)
                    principal = _evaluate(identity, actor, current, permission, now)
                    yield AuthorizedMutation(connection, principal, guard)
        except AuthorizationError as error:
            self._audit_denial(error)
            raise
        except (SQLAlchemyError, AuditWriteError):
            raise AuthorizationError("SERVICE_UNAVAILABLE") from None
        except AdminGuardError as error:
            if error.code != "SERVICE_UNAVAILABLE":
                raise
            raise AuthorizationError("SERVICE_UNAVAILABLE") from None

    def record_successful_activity(
        self,
        token: str | None,
        permission: Permission,
        *,
        user_initiated: bool,
    ) -> None:
        """Call only after a successful protected action."""
        if not user_initiated:
            return
        with self.mutation(token, permission) as authorized:
            self._touch(authorized)

    def _touch(self, authorized: AuthorizedMutation) -> None:
        now = self.clock()
        authorized.connection.execute(
            update(_SESSION)
            .where(
                _SESSION.c.id == authorized.actor.session_id,
                _SESSION.c.revoked_at.is_(None),
                _SESSION.c.last_activity_at < now,
                _SESSION.c.last_activity_at > now - IDLE_TTL,
                _SESSION.c.absolute_expires_at > now,
            )
            .values(last_activity_at=now),
        )


@dataclass(frozen=True, slots=True, repr=False)
class RequestAuthorization:
    service: Authorization
    token: str | None = field(repr=False)
    user_initiated: bool

    def require(self, permission: Permission) -> Principal:
        try:
            return self.service.require(self.token, permission)
        except AuthorizationError as error:
            raise error.as_http_error() from None

    @contextmanager
    def mutation(
        self,
        permission: Permission,
        *,
        target_user_ids: Iterable[UUID] = (),
        protect_active_admins: bool = False,
        lock_refresh_tokens: bool = False,
    ) -> Iterator[AuthorizedMutation]:
        try:
            with self.service.mutation(
                self.token,
                permission,
                target_user_ids=target_user_ids,
                protect_active_admins=protect_active_admins,
                lock_refresh_tokens=lock_refresh_tokens,
            ) as authorized:
                yield authorized
        except AuthorizationError as error:
            raise error.as_http_error() from None

    def record_successful_activity(self, permission: Permission) -> None:
        try:
            self.service.record_successful_activity(
                self.token,
                permission,
                user_initiated=self.user_initiated,
            )
        except AuthorizationError as error:
            raise error.as_http_error() from None

    def record_mutation_activity(self, authorized: AuthorizedMutation) -> None:
        if self.user_initiated:
            self.service._touch(authorized)


def request_authorization(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(_BEARER)],
) -> RequestAuthorization:
    state = request.app.state
    try:
        config = getattr(state, "auth_config", None) or load_auth_config()
        engine = state.database_engine
    except (AuthConfigurationError, AttributeError):
        raise AuthorizationError("SERVICE_UNAVAILABLE").as_http_error() from None
    token = None
    if credentials is not None and len(request.headers.getlist("authorization")) == 1:
        token = credentials.credentials
    return RequestAuthorization(
        Authorization(engine, config, clock=getattr(state, "auth_clock", _utc_now)),
        token,
        request.headers.getlist("x-user-activity") == ["1"],
    )
