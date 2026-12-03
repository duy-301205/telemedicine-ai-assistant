from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.engine import Connection

from app.db.auth_models import AdminGuard, User


class AdminGuardError(RuntimeError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, slots=True, repr=False)
class LockedAdminGuard:
    """The guard row remains locked until the caller completes its transaction."""

    _connection: Connection

    def has_admin(self) -> bool:
        return self._connection.scalar(
            select(
                select(User.id).where(User.role == "ADMIN").exists(),
            )
        )

    def ensure_active_admin_after(
        self,
        target_id: UUID,
        *,
        role: Literal["ADMIN", "DOCTOR", "STAFF"],
        status: Literal["ACTIVE", "LOCKED"],
    ) -> None:
        """Call after locking actor and target users, before changing the target."""
        if role == "ADMIN" and status == "ACTIVE":
            return
        remaining = self._connection.scalar(
            select(
                select(User.id)
                .where(
                    User.role == "ADMIN",
                    User.status == "ACTIVE",
                    User.id != target_id,
                )
                .exists(),
            )
        )
        if not remaining:
            raise AdminGuardError("LAST_ACTIVE_ADMIN")


def lock_admin_guard(connection: Connection) -> LockedAdminGuard:
    """Take the fixed row before locking any users, in READ COMMITTED."""
    if (
        not connection.in_transaction()
        or connection.get_isolation_level() != "READ COMMITTED"
    ):
        raise AdminGuardError("SERVICE_UNAVAILABLE")
    guard = connection.scalar(
        select(AdminGuard.id).where(AdminGuard.id == 1).with_for_update()
    )
    if guard != 1:
        raise AdminGuardError("SERVICE_UNAVAILABLE")
    return LockedAdminGuard(connection)
