"""Authorized consultation reads."""

from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from starlette.exceptions import HTTPException

from app.db.consultation_models import (
    Consultation,
    ConsultationMeeting,
    ConsultationOutcome,
)
from app.modules.audit.service import write_audit
from app.modules.consultations import report_service
from app.modules.consultations.authorization import authorized_consultation_mutation
from app.modules.consultations.idempotency import (
    canonical_request_digest,
    mutation_receipt_key,
)
from app.modules.consultations.schemas import (
    ConsultationDoctor,
    ConsultationHistory,
    ConsultationStaff,
    ConsultationSummary,
    MeetingReadiness,
    Outcome,
)
from app.modules.consultations.zoom_service import bind_room, require_room

_CONSULTATIONS = Consultation.__table__
_MEETINGS = ConsultationMeeting.__table__
_OUTCOMES = ConsultationOutcome.__table__


def _scoped_row(connection, table, case_id, consultation_id):
    return (
        connection.execute(
            select(table).where(
                table.c.case_id == case_id, table.c.consultation_id == consultation_id
            )
        )
        .mappings()
        .one_or_none()
    )


def _project(connection, access, row):
    summary = ConsultationSummary(
        id=row["id"],
        sequence=row["sequence"],
        state=row["state"],
        createdAt=row["created_at"],
        startedAt=row["started_at"],
        completedAt=row["completed_at"],
    )
    if not access.full_clinical_access:
        return ConsultationStaff(summary=summary)
    case_id, consultation_id = row["case_id"], row["id"]
    meeting = _scoped_row(connection, _MEETINGS, case_id, consultation_id)
    outcome = _scoped_row(connection, _OUTCOMES, case_id, consultation_id)
    report = report_service._confirmed_row(
        connection, case_id, row["confirmed_report_id"]
    )
    current_id = report_service._confirmed_current_id(connection, case_id)
    can_manage = (
        access.responsible_doctor
        and access.actor.user_id == row["host_doctor_id"]
        and row["state"] != "COMPLETED"
    )
    return ConsultationDoctor(
        summary=summary,
        revision=row["revision"],
        hostDoctorId=row["host_doctor_id"],
        confirmedReport=report_service._summary(
            report, current_id, connection, case_id
        ),
        meeting=MeetingReadiness(
            linked=meeting is not None,
            observation=meeting["observation"] if meeting else "UNKNOWN",
            observedAt=meeting["observed_at"] if meeting else None,
            meetingKey=meeting["meeting_key"] if meeting else None,
        ),
        outcome=Outcome(
            notes=outcome["notes"],
            result=outcome["result"],
            savedBy=outcome["saved_by"],
            savedAt=outcome["saved_at"],
        )
        if outcome
        else None,
        canManage=can_manage,
        canRequestJoin=(
            meeting is not None
            and row["state"] == "IN_PROGRESS"
            and (access.actor.user_id != row["host_doctor_id"] or can_manage)
        ),
    )


def get_consultation(auth, case_id: UUID, consultation_id: UUID):
    with report_service._read(auth, case_id) as (connection, access):
        row = (
            connection.execute(
                select(_CONSULTATIONS).where(
                    _CONSULTATIONS.c.case_id == case_id,
                    _CONSULTATIONS.c.id == consultation_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "NOT_FOUND")
        return _project(connection, access, row)


def history(auth, case_id: UUID, *, before_sequence: int | None, limit: int):
    query = select(_CONSULTATIONS).where(_CONSULTATIONS.c.case_id == case_id)
    if before_sequence is not None:
        query = query.where(_CONSULTATIONS.c.sequence < before_sequence)
    query = query.order_by(_CONSULTATIONS.c.sequence.desc()).limit(limit + 1)
    with report_service._read(auth, case_id) as (connection, access):
        rows = connection.execute(query).mappings().all()
        return ConsultationHistory(
            items=[_project(connection, access, row) for row in rows[:limit]],
            nextBeforeSequence=rows[limit - 1]["sequence"]
            if len(rows) > limit
            else None,
        )


def _get_row(connection, case_id, consultation_id):
    row = (
        connection.execute(
            select(_CONSULTATIONS).where(
                _CONSULTATIONS.c.case_id == case_id,
                _CONSULTATIONS.c.id == consultation_id,
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(404, "NOT_FOUND")
    return row


def _require_eligible_report(connection, case_id, report_id):
    report = report_service._confirmed_row(connection, case_id, report_id)
    current_id = report_service._confirmed_current_id(connection, case_id)
    if current_id != report_id:
        raise HTTPException(409, "CONFIRMED_CURRENT_CHANGED")
    if not report_service._summary(
        report, current_id, connection, case_id
    ).source.canConfirm:
        raise HTTPException(409, "DOCTOR_REPORT_SOURCE_STALE")


_ACTIONS = {
    "CREATE_CONSULTATION": "CONSULTATION_CREATED",
    "UPDATE_PREPARATION": "CONSULTATION_LINKED",
    "START_CONSULTATION": "CONSULTATION_STARTED",
    "SAVE_OUTCOME": "CONSULTATION_OUTCOME_SAVED",
    "COMPLETE_CONSULTATION": "CONSULTATION_COMPLETED",
}


def mutate(auth, request, case_id, operation, payload, key_value, consultation_id=None):
    with authorized_consultation_mutation(auth, request, case_id) as (mutation, access):
        connection, actor = mutation.connection, mutation.actor
        row = (
            _get_row(connection, case_id, consultation_id) if consultation_id else None
        )
        if not access.responsible_doctor or (
            row and row["host_doctor_id"] != actor.user_id
        ):
            raise HTTPException(403, "ACCESS_DENIED")
        key = mutation_receipt_key(
            actor_user_id=actor.user_id,
            case_id=case_id,
            operation=operation,
            target_key=str(consultation_id) if consultation_id else "collection",
            idempotency_key=key_value,
        )
        digest = canonical_request_digest(payload)
        receipt = report_service._receipt(connection, key, digest)
        if receipt:
            return _project(
                connection,
                access,
                _get_row(connection, case_id, receipt["resource_id"]),
            )
        now = auth.service.clock()
        if row is None:
            _require_eligible_report(connection, case_id, payload.confirmedReportId)
            if (
                connection.scalar(
                    select(_CONSULTATIONS.c.id).where(
                        _CONSULTATIONS.c.case_id == case_id,
                        _CONSULTATIONS.c.state != "COMPLETED",
                    )
                )
                is not None
            ):
                raise HTTPException(409, "CONSULTATION_UNFINISHED_EXISTS")
            sequence = connection.scalar(
                select(func.coalesce(func.max(_CONSULTATIONS.c.sequence), 0) + 1).where(
                    _CONSULTATIONS.c.case_id == case_id
                )
            )
            consultation_id = uuid4()
            statement = _CONSULTATIONS.insert().values(
                id=consultation_id,
                case_id=case_id,
                sequence=sequence,
                state="PREPARING",
                revision=1,
                host_doctor_id=actor.user_id,
                confirmed_report_id=payload.confirmedReportId,
                created_at=now,
            )
        else:
            required_state = (
                "PREPARING"
                if operation in {"UPDATE_PREPARATION", "START_CONSULTATION"}
                else "IN_PROGRESS"
            )
            if row["state"] != required_state:
                raise HTTPException(409, "CONSULTATION_STATE_CONFLICT")
            if row["revision"] != payload.expectedRevision:
                raise HTTPException(409, "CONSULTATION_CHANGED")
            values = {"revision": row["revision"] + 1}
            if operation == "UPDATE_PREPARATION":
                _require_eligible_report(connection, case_id, payload.confirmedReportId)
                values["confirmed_report_id"] = payload.confirmedReportId
                if payload.meetingKey is not None:
                    bind_room(connection, row, payload.meetingKey, actor.user_id)
            elif operation == "START_CONSULTATION":
                _require_eligible_report(
                    connection, case_id, row["confirmed_report_id"]
                )
                require_room(connection, row)
                values.update(state="IN_PROGRESS", started_at=now)
            else:
                outcome = dict(
                    notes=payload.notes,
                    result=payload.result,
                    saved_by=actor.user_id,
                    saved_at=now,
                )
                connection.execute(
                    insert(_OUTCOMES)
                    .values(case_id=case_id, consultation_id=consultation_id, **outcome)
                    .on_conflict_do_update(
                        index_elements=[_OUTCOMES.c.consultation_id], set_=outcome
                    )
                )
                if operation == "COMPLETE_CONSULTATION":
                    values.update(state="COMPLETED", completed_at=now)
            statement = (
                _CONSULTATIONS.update()
                .where(
                    _CONSULTATIONS.c.case_id == case_id,
                    _CONSULTATIONS.c.id == consultation_id,
                )
                .values(**values)
            )
        saved = (
            connection.execute(statement.returning(*_CONSULTATIONS.c)).mappings().one()
        )
        report_service._record_receipt(
            connection,
            key=key,
            digest=digest,
            resource_id=consultation_id,
            revision=saved["revision"],
            status=201 if row is None else 200,
            now=now,
        )
        write_audit(
            connection,
            action=_ACTIONS[operation],
            outcome="SUCCESS",
            occurred_at=now,
            actor_user_id=actor.user_id,
            case_id=case_id,
        )
        auth.record_mutation_activity(mutation)
        return _project(connection, access, saved)
