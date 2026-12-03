from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from app.db.auth_models import User
from app.modules.audit.service import AuditWriteError, warn_audit_failure, write_audit
from app.modules.authentication.credentials import (
    CredentialServiceError,
    hash_new_password,
    validate_new_password,
    verify_password,
)
from app.modules.authentication.rate_limit import LoginLimiter, LoginRejection
from app.modules.authentication.sessions import SessionService, revoke_user_sessions
from app.modules.authorization.dependencies import Permission, RequestAuthorization


class PasswordChangeError(RuntimeError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def change_own_password(
    credentials: RequestAuthorization,
    limiter: LoginLimiter,
    sessions: SessionService,
    *,
    current_password: str,
    new_password: str,
) -> None:
    try:
        # Keep this slot through both hashes and release it before taking the write locks.
        with limiter.verifier():
            principal = credentials.require(Permission.CHANGE_PASSWORD)
            with sessions.engine.connect() as connection:
                stored = connection.scalar(
                    select(User.password_hash).where(User.id == principal.user_id)
                )
            if not verify_password(current_password, stored).valid:
                raise PasswordChangeError("CURRENT_PASSWORD_INVALID")
            replacement = hash_new_password(
                new_password, email=principal.email, display_name=principal.display_name
            )
    except (LoginRejection, CredentialServiceError, SQLAlchemyError):
        raise PasswordChangeError("SERVICE_UNAVAILABLE") from None

    # The authorization lock includes all sessions of the actor, who is also the target.
    with credentials.mutation(
        Permission.CHANGE_PASSWORD, target_user_ids=(principal.user_id,)
    ) as authorized:
        conn = authorized.connection
        actor = authorized.actor
        current_hash = conn.scalar(
            select(User.password_hash).where(User.id == actor.user_id)
        )
        if current_hash != stored:
            raise PasswordChangeError("CURRENT_PASSWORD_INVALID")
        validate_new_password(
            new_password, email=actor.email, display_name=actor.display_name
        )
        now = sessions.clock(conn)
        conn.execute(
            update(User)
            .where(User.id == actor.user_id)
            .values(
                password_hash=replacement,
                must_change_password=False,
                updated_at=now,
            )
        )
        revoke_user_sessions(
            conn, actor.user_id, reason="PASSWORD_CHANGED", clock=lambda _: now
        )
        try:
            write_audit(
                conn,
                action="PASSWORD_CHANGED",
                outcome="SUCCESS",
                occurred_at=now,
                actor_user_id=actor.user_id,
                target_user_id=actor.user_id,
            )
        except AuditWriteError:
            warn_audit_failure(action="PASSWORD_CHANGED")
            raise
