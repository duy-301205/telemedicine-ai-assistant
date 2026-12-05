from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import exists, false, or_, select
from sqlalchemy.engine import Connection, RowMapping
from sqlalchemy.sql.elements import ColumnElement
from starlette.exceptions import HTTPException

from app.db.auth_models import User
from app.db.medical_record_models import MedicalCase, MedicalCaseMember
from app.modules.authorization.dependencies import (
    AuthorizedMutation,
    Permission,
    Principal,
    RequestAuthorization,
    Role,
)

_CASES = MedicalCase.__table__
_MEMBERS = MedicalCaseMember.__table__
_USERS = User.__table__
_CLINICAL_ROLES = frozenset({Role.DOCTOR, Role.STAFF})


def require_case_role(actor: Principal) -> None:
    """Authorize case creation and access to the case collection."""
    if actor.role not in _CLINICAL_ROLES:
        raise HTTPException(403, detail="ACCESS_DENIED")


def require_assignee_lookup(actor: Principal) -> None:
    if actor.role != Role.STAFF:
        raise HTTPException(403, detail="ACCESS_DENIED")


def case_visibility(
    actor: Principal, *, manage_members: bool = False
) -> ColumnElement[bool]:
    """Scope queries using the principal returned by the Feature 002 guard."""
    if actor.role not in _CLINICAL_ROLES:
        return false()

    responsible = (
        _CASES.c.responsible_doctor_id == actor.user_id
        if actor.role == Role.DOCTOR
        else false()
    )
    if manage_members:
        return responsible
    membership = exists().where(
        _MEMBERS.c.case_id == _CASES.c.id,
        _MEMBERS.c.user_id == actor.user_id,
    )
    return or_(responsible, membership)


def require_case(
    connection: Connection,
    actor: Principal,
    case_id: UUID,
    *,
    manage_members: bool = False,
) -> RowMapping:
    case = (
        connection.execute(
            select(_CASES).where(
                _CASES.c.id == case_id,
                case_visibility(actor, manage_members=manage_members),
            )
        )
        .mappings()
        .one_or_none()
    )
    if case is None:
        raise HTTPException(404, detail="NOT_FOUND")
    return case


@contextmanager
def authorized_case_mutation(
    authorization: RequestAuthorization,
    case_id: UUID,
    *,
    manage_members: bool = False,
    target_user_id: UUID | None = None,
) -> Iterator[tuple[AuthorizedMutation, RowMapping]]:
    """Hold 002 identity locks, then lock the case and recheck its scope."""
    targets = () if target_user_id is None else (target_user_id,)
    with authorization.mutation(
        Permission.ACCOUNT, target_user_ids=targets
    ) as mutation:
        connection = mutation.connection
        actor = mutation.actor
        case = require_case(connection, actor, case_id, manage_members=manage_members)
        connection.execute(
            select(_CASES.c.id).where(_CASES.c.id == case["id"]).with_for_update()
        ).scalar_one_or_none()
        # A concurrent revoke may have committed while the case lock was pending.
        yield (
            mutation,
            require_case(connection, actor, case_id, manage_members=manage_members),
        )


@contextmanager
def authorized_case_creation(
    authorization: RequestAuthorization, requested_doctor_id: UUID | None
) -> Iterator[tuple[AuthorizedMutation, UUID, UUID | None]]:
    targets = () if requested_doctor_id is None else (requested_doctor_id,)
    with authorization.mutation(
        Permission.ACCOUNT, target_user_ids=targets
    ) as mutation:
        responsible_id, initial_member_id = _case_assignment(
            mutation, requested_doctor_id
        )
        yield mutation, responsible_id, initial_member_id


def _case_assignment(
    mutation: AuthorizedMutation, requested_doctor_id: UUID | None
) -> tuple[UUID, UUID | None]:
    """Return the responsible doctor and optional initial member for creation.

    The 002 mutation holds the relevant user locks during this check.
    """
    actor = mutation.actor
    require_case_role(actor)
    if actor.role == Role.DOCTOR:
        if requested_doctor_id is not None:
            raise HTTPException(422, detail="VALIDATION_ERROR")
        return actor.user_id, None

    if requested_doctor_id is None:
        raise HTTPException(422, detail="VALIDATION_ERROR")
    require_case_access_target(
        mutation.connection, requested_doctor_id, doctor_only=True
    )
    return requested_doctor_id, actor.user_id


def require_case_access_target(
    connection: Connection, user_id: UUID, *, doctor_only: bool = False
) -> None:
    roles = (Role.DOCTOR,) if doctor_only else (Role.DOCTOR, Role.STAFF)
    eligible_user = connection.scalar(
        select(_USERS.c.id).where(
            _USERS.c.id == user_id,
            _USERS.c.status == "ACTIVE",
            _USERS.c.role.in_(roles),
        )
    )
    if eligible_user is None:
        raise HTTPException(409, detail="CASE_TARGET_INELIGIBLE")
