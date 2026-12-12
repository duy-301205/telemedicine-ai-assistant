from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import exists, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from starlette.exceptions import HTTPException

from app.db.auth_models import User
from app.db.consultation_models import (
    ConfirmedReportCurrent,
    ConfirmedReportVersion,
    Consultation,
)
from app.db.medical_record_models import MedicalCase, MedicalCaseMember, MedicalDocument
from app.db.report_models import ReportCurrent
from app.db.xray_models import XrayImage
from app.modules.audit.service import write_audit
from app.modules.authorization.dependencies import (
    Permission,
    RequestAuthorization,
    Role,
)
from app.modules.cases.authorization import (
    authorized_case_creation,
    authorized_case_mutation,
    case_visibility,
    require_assignee_lookup,
    require_case,
    require_case_access_target,
    require_case_role,
)

_cases = MedicalCase.__table__
_members = MedicalCaseMember.__table__
_documents = MedicalDocument.__table__
_users = User.__table__
_summary = (_cases.c.id, _cases.c.created_at, _cases.c.case_number)


def _case_summary(row):
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "case_code": f"MC{row['case_number']:03d}",
    }


def _case_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        timestamp, ident = cursor.split("|")
        created_at = datetime.fromisoformat(timestamp)
        if created_at.utcoffset() is not None:
            return created_at.astimezone(UTC), UUID(ident)
    except (ValueError, OverflowError):
        pass
    raise HTTPException(422, detail="VALIDATION_ERROR")


_consultations = Consultation.__table__.c
_active_state = (
    select(_consultations.state)
    .where(
        _consultations.case_id == _cases.c.id,
        _consultations.state.in_(("PREPARING", "IN_PROGRESS")),
    )
    .scalar_subquery()
)
_has_document = exists().where(_documents.c.case_id == _cases.c.id)
_has_xray = exists().where(XrayImage.case_id == _cases.c.id)
_has_confirmed = exists().where(ConfirmedReportCurrent.case_id == _cases.c.id)


def get_case_summary(auth: RequestAuthorization):
    actor = auth.require(Permission.ACCOUNT)
    require_case_role(actor)
    metrics = {"active_consultation_cases": _active_state.is_not(None)}
    if actor.role == Role.STAFF:
        metrics.update(
            missing_document_cases=~_has_document,
            missing_xray_cases=~_has_xray,
        )
    else:
        confirmed = exists().where(
            ConfirmedReportCurrent.case_id == ReportCurrent.case_id,
            ConfirmedReportVersion.id == ConfirmedReportCurrent.confirmed_report_id,
            ConfirmedReportVersion.ai_report_id == ReportCurrent.report_id,
        )
        metrics.update(
            responsible_cases=_cases.c.responsible_doctor_id == actor.user_id,
            pending_confirmation_cases=exists().where(
                ReportCurrent.case_id == _cases.c.id, ~confirmed
            ),
            completed_consultation_cases=exists().where(
                _consultations.case_id == _cases.c.id,
                _consultations.state == "COMPLETED",
            ),
        )
    query = (
        select(
            func.count().label("total_cases"),
            *(
                func.count().filter(condition).label(name)
                for name, condition in metrics.items()
            ),
        )
        .select_from(_cases)
        .where(case_visibility(actor))
    )
    with auth.service.engine.connect() as connection:
        result = connection.execute(query).mappings().one()
    auth.record_successful_activity(Permission.ACCOUNT)
    return dict(result)


def list_cases(
    auth: RequestAuthorization,
    limit: int,
    cursor: str | None,
    case_code: str | None = None,
):
    actor = auth.require(Permission.ACCOUNT)
    require_case_role(actor)
    query = (
        select(
            *_summary,
            _has_document.label("has_document"),
            _has_xray.label("has_xray"),
            _has_confirmed.label("has_confirmed_report"),
            _active_state.label("active_consultation_state"),
        )
        .where(case_visibility(actor))
        .order_by(_cases.c.created_at.desc(), _cases.c.id.desc())
        .limit(limit + 1)
    )
    if cursor is not None:
        query = query.where(
            tuple_(_cases.c.created_at, _cases.c.id) < _case_cursor(cursor)
        )
    if case_code is not None:
        case_number = int(case_code[2:])
        if not 1 <= case_number <= 2**63 - 1:
            raise HTTPException(422, detail="VALIDATION_ERROR")
        query = query.where(_cases.c.case_number == case_number)
    with auth.service.engine.connect() as connection:
        rows = connection.execute(query).mappings().all()
    items = rows[:limit]
    next_cursor = None
    if len(rows) > limit:
        last = items[-1]
        next_cursor = f"{last['created_at'].isoformat()}|{last['id']}"
    auth.record_successful_activity(Permission.ACCOUNT)
    return {
        "items": [
            dict(
                _case_summary(item),
                has_document=item["has_document"],
                has_xray=item["has_xray"],
                has_confirmed_report=item["has_confirmed_report"],
                active_consultation_state=item["active_consultation_state"],
            )
            for item in items
        ],
        "next_cursor": next_cursor,
    }


def create_case(auth: RequestAuthorization, doctor_id: UUID | None):
    require_case_role(auth.require(Permission.ACCOUNT))
    with authorized_case_creation(auth, doctor_id) as (
        mutation,
        doctor,
        initial_member,
    ):
        connection, actor = mutation.connection, mutation.actor
        now = auth.service.clock()
        case = (
            connection.execute(
                _cases.insert()
                .values(
                    id=uuid4(),
                    created_at=now,
                    created_by_user_id=actor.user_id,
                    responsible_doctor_id=doctor,
                )
                .returning(*_summary)
            )
            .mappings()
            .one()
        )
        if initial_member is not None:
            connection.execute(
                _members.insert().values(
                    case_id=case["id"],
                    user_id=initial_member,
                    granted_by_user_id=actor.user_id,
                    granted_at=now,
                )
            )
        write_audit(
            connection,
            action="CASE_CREATED",
            outcome="SUCCESS",
            actor_user_id=actor.user_id,
            occurred_at=now,
        )
        auth.record_mutation_activity(mutation)
    return _case_summary(case)


def get_case(auth: RequestAuthorization, case_id: UUID):
    actor = auth.require(Permission.ACCOUNT)
    with auth.service.engine.connect() as connection:
        # Use one statement so authorization and document metadata share a snapshot.
        case = (
            connection.execute(
                select(
                    *_summary,
                    case_visibility(actor, manage_members=True).label(
                        "can_manage_access"
                    ),
                    *[
                        _documents.c[name].label(f"document_{name}")
                        for name in (
                            "id",
                            "case_id",
                            "original_filename",
                            "size_bytes",
                            "page_count",
                            "uploaded_at",
                        )
                    ],
                )
                .select_from(
                    _cases.outerjoin(_documents, _documents.c.case_id == _cases.c.id)
                )
                .where(_cases.c.id == case_id, case_visibility(actor))
            )
            .mappings()
            .one_or_none()
        )
    if case is None:
        raise HTTPException(404, detail="NOT_FOUND")
    document = None
    if case["document_id"] is not None:
        document = {
            key.removeprefix("document_"): value
            for key, value in case.items()
            if key.startswith("document_")
        }
    auth.record_successful_activity(Permission.ACCOUNT)
    return {
        **_case_summary(case),
        "can_manage_access": case["can_manage_access"],
        "document": document,
    }


def list_members(auth: RequestAuthorization, case_id: UUID):
    actor = auth.require(Permission.ACCOUNT)
    with auth.service.engine.connect().execution_options(
        isolation_level="REPEATABLE READ"
    ) as connection:
        require_case(connection, actor, case_id, manage_members=True)
        items = (
            connection.execute(
                select(_members.c.user_id, _members.c.granted_at)
                .where(
                    _members.c.case_id == case_id, _members.c.user_id != actor.user_id
                )
                .order_by(_members.c.user_id)
            )
            .mappings()
            .all()
        )
    auth.record_successful_activity(Permission.ACCOUNT)
    return {"items": items}


def list_account_options(
    auth: RequestAuthorization, *, case_id: UUID | None, limit: int, cursor: UUID | None
):
    actor = auth.require(Permission.ACCOUNT)
    if case_id is None:
        require_assignee_lookup(actor)
    roles = (Role.DOCTOR,) if case_id is None else (Role.DOCTOR, Role.STAFF)
    query = (
        select(_users.c.id, _users.c.display_name, _users.c.role)
        .where(_users.c.status == "ACTIVE", _users.c.role.in_(roles))
        .order_by(_users.c.id)
        .limit(limit + 1)
    )
    if cursor is not None:
        query = query.where(_users.c.id > cursor)
    with auth.service.engine.connect().execution_options(
        isolation_level="REPEATABLE READ"
    ) as connection:
        if case_id is not None:
            require_case(connection, actor, case_id, manage_members=True)
            query = query.where(
                _users.c.id != actor.user_id,
                ~exists().where(
                    _members.c.case_id == case_id, _members.c.user_id == _users.c.id
                ),
            )
        rows = connection.execute(query).mappings().all()
    auth.record_successful_activity(Permission.ACCOUNT)
    return {
        "items": rows[:limit],
        "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None,
    }


def change_membership(
    auth: RequestAuthorization, case_id: UUID, user_id: UUID, *, grant: bool
) -> None:
    actor = auth.require(Permission.ACCOUNT)
    with auth.service.engine.connect() as connection:
        require_case(connection, actor, case_id, manage_members=True)
    with authorized_case_mutation(
        auth, case_id, manage_members=True, target_user_id=user_id
    ) as (mutation, case):
        connection, actor = mutation.connection, mutation.actor
        if user_id == case["responsible_doctor_id"]:
            raise HTTPException(409, detail="CASE_TARGET_INELIGIBLE")
        now = auth.service.clock()
        if grant:
            require_case_access_target(connection, user_id)
            statement = (
                insert(_members)
                .values(
                    case_id=case_id,
                    user_id=user_id,
                    granted_by_user_id=actor.user_id,
                    granted_at=now,
                )
                .on_conflict_do_nothing(
                    index_elements=[_members.c.case_id, _members.c.user_id]
                )
            )
        else:
            statement = _members.delete().where(
                _members.c.case_id == case_id,
                _members.c.user_id == user_id,
            )
        if connection.scalar(statement.returning(_members.c.user_id)) is not None:
            write_audit(
                connection,
                action="CASE_ACCESS_GRANTED" if grant else "CASE_ACCESS_REVOKED",
                outcome="SUCCESS",
                actor_user_id=actor.user_id,
                target_user_id=user_id,
                occurred_at=now,
            )
        auth.record_mutation_activity(mutation)
