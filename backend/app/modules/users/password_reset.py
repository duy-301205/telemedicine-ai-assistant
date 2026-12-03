from uuid import UUID

from sqlalchemy import update

from app.db.auth_models import User
from app.modules.audit.service import write_audit
from app.modules.authentication.credentials import (
    hash_new_password,
    validate_new_password,
)
from app.modules.authentication.rate_limit import LoginLimiter
from app.modules.authentication.sessions import revoke_user_sessions
from app.modules.authorization.dependencies import Permission, RequestAuthorization
from app.modules.users.service import _find


def reset_password(
    auth: RequestAuthorization, limiter: LoginLimiter, target_id: UUID, password: str
) -> None:
    with limiter.verifier():
        auth.require(Permission.ADMIN)
        with auth.service.engine.connect() as conn:
            target = _find(conn, target_id)
        replacement = hash_new_password(
            password, email=target.email, display_name=target.display_name
        )

    with auth.mutation(Permission.ADMIN, target_user_ids=(target_id,)) as mutation:
        conn = mutation.connection
        target = _find(conn, target_id)
        validate_new_password(
            password, email=target.email, display_name=target.display_name
        )
        now = auth.service.clock()
        conn.execute(
            update(User)
            .where(User.id == target_id)
            .values(
                password_hash=replacement,
                must_change_password=True,
                updated_at=now,
            )
        )
        revoke_user_sessions(
            conn, target_id, reason="PASSWORD_RESET", clock=lambda _: now
        )
        write_audit(
            conn,
            action="PASSWORD_RESET",
            outcome="SUCCESS",
            occurred_at=now,
            actor_user_id=mutation.actor.user_id,
            target_user_id=target_id,
        )
        auth.record_mutation_activity(mutation)
