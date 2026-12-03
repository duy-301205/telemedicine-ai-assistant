from sqlalchemy import select, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

from app.db.auth_models import User
from app.modules.audit.service import AuditWriteError, warn_audit_failure, write_audit
from app.modules.authentication.credentials import verify_password
from app.modules.authentication.sessions import (
    SessionCredentials,
    SessionError,
    SessionService,
)


class LoginService:
    def __init__(self, sessions: SessionService) -> None:
        self.sessions = sessions

    def verify(
        self, connection: Connection, email: str, password: str
    ) -> SessionCredentials | None:
        """Verify in PAIR, then use the session service's locked credential recheck."""
        candidate = connection.execute(
            select(User.id, User.status, User.password_hash).where(User.email == email),
        ).one_or_none()
        stored = (
            candidate.password_hash
            if candidate and candidate.status == "ACTIVE"
            else None
        )
        verified = verify_password(password, stored)
        try:
            if candidate is not None and stored is not None and verified.valid:
                try:
                    grant = self.sessions.open_session(
                        connection,
                        user_id=candidate.id,
                        verified_password_hash=stored,
                    )
                except SessionError as error:
                    if error.code != "INVALID_CREDENTIALS":
                        raise
                else:
                    if verified.replacement_hash is not None:
                        connection.execute(
                            update(User)
                            .where(User.id == candidate.id)
                            .values(
                                password_hash=verified.replacement_hash,
                                updated_at=self.sessions.clock(connection),
                            ),
                        )
                    return grant
            write_audit(
                connection,
                action="LOGIN",
                outcome="FAILURE",
                actor_kind="SYSTEM",
                occurred_at=self.sessions.clock(connection),
                reason_code="INVALID_CREDENTIALS",
            )
        except AuditWriteError:
            warn_audit_failure(action="LOGIN")
            raise
        return None

    def audit_rate_limit(self) -> None:
        try:
            with self.sessions.engine.begin() as connection:
                write_audit(
                    connection,
                    action="LOGIN_RATE_LIMITED",
                    outcome="DENIED",
                    actor_kind="SYSTEM",
                    occurred_at=self.sessions.clock(connection),
                    reason_code="LOGIN_RATE_LIMITED",
                )
        except (AuditWriteError, SQLAlchemyError):
            warn_audit_failure(action="LOGIN_RATE_LIMITED")
