from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from app.db.auth_models import User
from app.modules.audit.service import write_audit
from app.modules.authentication.credentials import build_user_credentials
from app.modules.authentication.rate_limit import LoginLimiter
from app.modules.authentication.sessions import revoke_user_sessions
from app.modules.authorization.dependencies import (
    Permission,
    RequestAuthorization,
    Role,
)
from app.modules.users.admin_guard import AdminGuardError

PUBLIC = (
    User.id,
    User.email,
    User.display_name,
    User.role,
    User.status,
    User.must_change_password,
)


def _find(connection, user_id: UUID):
    row = (
        connection.execute(select(*PUBLIC).where(User.id == user_id))
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(404, detail="USER_NOT_FOUND")
    return row


def list_users(auth: RequestAuthorization, page: int, page_size: int):
    auth.require(Permission.ADMIN)
    with auth.service.engine.connect().execution_options(
        isolation_level="REPEATABLE READ"
    ) as conn:
        total = conn.scalar(select(func.count()).select_from(User))
        items = (
            conn.execute(
                select(*PUBLIC)
                .order_by(User.email)
                .limit(page_size)
                .offset(min((page - 1) * page_size, total))
            )
            .mappings()
            .all()
        )
    auth.record_successful_activity(Permission.ADMIN)
    return {"items": items, "page": page, "page_size": page_size, "total": total}


def get_user(auth: RequestAuthorization, user_id: UUID):
    auth.require(Permission.ADMIN)
    with auth.service.engine.connect() as conn:
        result = _find(conn, user_id)
    auth.record_successful_activity(Permission.ADMIN)
    return result


def create_user(
    auth: RequestAuthorization,
    limiter: LoginLimiter,
    email: str,
    display_name: str,
    role: Role,
    password: str,
):
    auth.require(Permission.ADMIN)
    with limiter.verifier():
        credentials = build_user_credentials(
            email, password, temporary=True, display_name=display_name
        )
    with auth.mutation(
        Permission.ADMIN, protect_active_admins=role is Role.ADMIN
    ) as mutation:
        conn = mutation.connection
        now = auth.service.clock()
        result = (
            conn.execute(
                insert(User)
                .values(
                    id=uuid4(),
                    email=credentials.email,
                    display_name=display_name,
                    role=role.value,
                    status="ACTIVE",
                    password_hash=credentials.password_hash,
                    must_change_password=True,
                    created_at=now,
                    updated_at=now,
                )
                .on_conflict_do_nothing(index_elements=[User.email])
                .returning(*PUBLIC)
            )
            .mappings()
            .one_or_none()
        )
        if result is None:
            raise HTTPException(409, detail="EMAIL_ALREADY_EXISTS")
        write_audit(
            conn,
            action="USER_CREATED",
            outcome="SUCCESS",
            occurred_at=now,
            actor_user_id=mutation.actor.user_id,
            target_user_id=result.id,
        )
        auth.record_mutation_activity(mutation)
    return result


def change_user(
    auth: RequestAuthorization,
    user_id: UUID,
    *,
    display_name: str | None = None,
    role: Role | None = None,
    status: str | None = None,
):
    with auth.mutation(
        Permission.ADMIN,
        target_user_ids=(user_id,),
        protect_active_admins=role is not None or status is not None,
    ) as mutation:
        conn = mutation.connection
        before = _find(conn, user_id)
        changed_role = role is not None and role.value != before.role
        changed_status = status is not None and status != before.status
        new_role = role.value if changed_role else before.role
        new_status = status if changed_status else before.status
        if (
            before.role == "ADMIN"
            and before.status == "ACTIVE"
            and (changed_role or changed_status)
        ):
            try:
                mutation.admin_guard.ensure_active_admin_after(
                    user_id, role=new_role, status=new_status
                )
            except AdminGuardError as error:
                if error.code != "LAST_ACTIVE_ADMIN":
                    raise
                raise HTTPException(409, detail=error.code) from None
        now = auth.service.clock()
        fields = {}
        actions = []
        if display_name is not None and display_name != before.display_name:
            fields["display_name"] = display_name
            actions.append("USER_UPDATED")
        if changed_role:
            fields["role"] = new_role
            actions.append("ROLE_CHANGED")
        if changed_status:
            fields["status"] = new_status
            actions.append("USER_LOCKED" if new_status == "LOCKED" else "USER_UNLOCKED")
        result = before
        if fields:
            result = (
                conn.execute(
                    update(User)
                    .where(User.id == user_id)
                    .values(
                        **fields,
                        updated_at=now,
                    )
                    .returning(*PUBLIC)
                )
                .mappings()
                .one()
            )
        revokes = changed_role or (changed_status and new_status == "LOCKED")
        if revokes:
            revoke_user_sessions(
                conn,
                user_id,
                reason="ROLE_CHANGED" if changed_role else "USER_LOCKED",
                clock=lambda _: now,
            )
        for action in actions:
            write_audit(
                conn,
                action=action,
                outcome="SUCCESS",
                occurred_at=now,
                actor_user_id=mutation.actor.user_id,
                target_user_id=user_id,
            )
        auth.record_mutation_activity(mutation)
    return result
