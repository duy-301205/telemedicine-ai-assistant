"""Feature 006 access checks layered on the current 002 identity guard."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from fastapi import Request
from sqlalchemy.engine import Connection, RowMapping
from starlette.exceptions import HTTPException

from app.core.auth_config import AuthConfig, load_auth_config
from app.modules.authorization.dependencies import (
    AuthorizedMutation,
    Permission,
    Principal,
    RequestAuthorization,
    Role,
)
from app.modules.cases.authorization import authorized_case_mutation, require_case


@dataclass(frozen=True, slots=True)
class ConsultationAccess:
    actor: Principal
    case: RowMapping
    full_clinical_access: bool
    responsible_doctor: bool


def require_consultation_read(
    authorization: RequestAuthorization, connection: Connection, case_id: UUID
) -> ConsultationAccess:
    """D5 guard first; then hide ADMIN/out-of-case resources using 003 scope."""
    actor = authorization.require(Permission.ACCOUNT)
    case = require_case(connection, actor, case_id)
    if actor.role not in {Role.DOCTOR, Role.STAFF}:
        # `require_case` already hides ADMIN and unknown roles as 404.
        raise HTTPException(404, detail="NOT_FOUND")
    return ConsultationAccess(
        actor=actor,
        case=case,
        full_clinical_access=actor.role is Role.DOCTOR,
        responsible_doctor=(
            actor.role is Role.DOCTOR and case["responsible_doctor_id"] == actor.user_id
        ),
    )


def require_doctor_case(
    authorization: RequestAuthorization, connection: Connection, case_id: UUID
) -> ConsultationAccess:
    """Resolve case scope before enforcing the DOCTOR operation role."""
    access = require_consultation_read(authorization, connection, case_id)
    if access.actor.role is not Role.DOCTOR:
        raise HTTPException(403, detail="ACCESS_DENIED")
    return access


def require_responsible_doctor(
    authorization: RequestAuthorization, connection: Connection, case_id: UUID
) -> ConsultationAccess:
    """D6: host-only actions belong to the currently eligible case doctor."""
    access = require_consultation_read(authorization, connection, case_id)
    if not access.responsible_doctor:
        raise HTTPException(403, detail="ACCESS_DENIED")
    return access


def require_origin_csrf(request: Request, config: AuthConfig | None = None) -> None:
    """Repeat the 002 browser mutation guard for route/service-level use."""
    if request.method.upper() not in {"POST", "PUT", "PATCH", "DELETE"}:
        raise HTTPException(405, detail="METHOD_NOT_ALLOWED")
    expected = config or getattr(request.app.state, "auth_config", None)
    if expected is None:
        expected = load_auth_config()
    if request.headers.getlist("origin") != [
        expected.origin
    ] or request.headers.getlist("x-csrf-protection") != ["1"]:
        raise HTTPException(403, detail="CSRF_REJECTED")


@contextmanager
def authorized_consultation_mutation(
    authorization: RequestAuthorization,
    request: Request,
    case_id: UUID,
    *,
    host_only: bool = False,
) -> Iterator[tuple[AuthorizedMutation, ConsultationAccess]]:
    """Check browser intent, then lock/recheck identity → case → current role."""
    require_origin_csrf(request)
    with authorized_case_mutation(authorization, case_id) as (mutation, case):
        actor = mutation.actor
        # `authorized_case_mutation` establishes D1/D2/D4/D5 case scope and
        # reacquires it after the case lock. Enforce operation privilege after.
        if actor.role is not Role.DOCTOR:
            raise HTTPException(403, detail="ACCESS_DENIED")
        responsible = case["responsible_doctor_id"] == actor.user_id
        if host_only and not responsible:
            raise HTTPException(403, detail="ACCESS_DENIED")
        yield (
            mutation,
            ConsultationAccess(
                actor=actor,
                case=case,
                full_clinical_access=True,
                responsible_doctor=responsible,
            ),
        )


__all__ = [
    "ConsultationAccess",
    "authorized_consultation_mutation",
    "require_consultation_read",
    "require_doctor_case",
    "require_origin_csrf",
    "require_responsible_doctor",
]
