"""Doctor-authored drafts and immutable confirmed report versions."""

from contextlib import contextmanager
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException
from starlette.requests import Request

from app.db.auth_models import User
from app.db.consultation_models import (
    ConfirmedReportCurrent,
    ConfirmedReportVersion,
    ConsultationFeatureMutationReceipt,
    DoctorReportDraft,
)
from app.db.report_models import ReportCurrent, ReportVersion
from app.modules.audit.service import AuditWriteError, write_audit
from app.modules.authorization.dependencies import (
    Permission,
    RequestAuthorization,
    Role,
)
from app.modules.cases.authorization import authorized_case_mutation
from app.modules.consultations.authorization import (
    authorized_consultation_mutation,
    require_consultation_read,
    require_doctor_case,
)
from app.modules.consultations.export import (
    DEFAULT_CONFIRMED_REPORT_RENDERER,
    ConfirmedReportExportProjection,
)
from app.modules.consultations.idempotency import (
    canonical_request_digest,
    mutation_receipt_key,
)
from app.modules.consultations.schemas import (
    ConfirmedDetail,
    ConfirmedHistory,
    ConfirmedSummary,
    ConfirmWrite,
    DoctorContent,
    DoctorWorkspace,
    Draft,
    DraftWrite,
    EffectiveStatement,
    SourceState,
)
from app.modules.reports.export import ReportExportError
from app.modules.reports.generator import DEFAULT_REPORT_GENERATOR
from app.modules.reports.schemas import ExportFormat, ReportContent, SourceSnapshot
from app.modules.reports.sources import (
    project_sources,
    source_fingerprint,
    source_readiness,
)

_DRAFTS = DoctorReportDraft.__table__
_VERSIONS = ConfirmedReportVersion.__table__
_CURRENT = ConfirmedReportCurrent.__table__
_RECEIPTS = ConsultationFeatureMutationReceipt.__table__
_AI_VERSIONS = ReportVersion.__table__
_AI_CURRENT = ReportCurrent.__table__
_GENERATOR = DEFAULT_REPORT_GENERATOR.identity
_SNAPSHOT_VERSION = 1


def _http(status: int, code: str):
    raise HTTPException(status, detail=code)


@contextmanager
def _read(auth: RequestAuthorization, case_id: UUID):
    try:
        with auth.service.engine.connect().execution_options(
            isolation_level="REPEATABLE READ"
        ) as connection:
            access = require_consultation_read(auth, connection, case_id)
            yield connection, access
        auth.record_successful_activity(Permission.ACCOUNT)
    except HTTPException:
        raise
    except SQLAlchemyError:
        _http(503, "SERVICE_UNAVAILABLE")


def _ai_row(connection: Connection, case_id: UUID, ai_report_id: UUID):
    row = (
        connection.execute(
            select(_AI_VERSIONS).where(
                _AI_VERSIONS.c.case_id == case_id, _AI_VERSIONS.c.id == ai_report_id
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        _http(404, "NOT_FOUND")
    return row


def _current_ai_id(connection: Connection, case_id: UUID):
    return connection.scalar(
        select(_AI_CURRENT.c.report_id).where(_AI_CURRENT.c.case_id == case_id)
    )


def _source_state(connection: Connection, case_id: UUID, ai_row) -> SourceState:
    snapshot = project_sources(connection, case_id)
    current_id = _current_ai_id(connection, case_id)
    saved_generator = (ai_row["generator_id"], ai_row["generator_version"])
    generator_changed = saved_generator != (_GENERATOR.id, _GENERATOR.version)
    is_current = ai_row["id"] == current_id
    stale = (
        ai_row["source_fingerprint"] != source_fingerprint(snapshot)
        or generator_changed
    )
    can_confirm = (
        is_current and not stale and source_readiness(snapshot, _GENERATOR).canGenerate
    )
    return SourceState(
        aiReportId=ai_row["id"],
        stale=stale,
        isCurrent=is_current,
        generatorChanged=generator_changed,
        canConfirm=can_confirm,
    )


def _draft(row) -> Draft:
    return Draft(
        id=row["id"],
        aiReportId=row["ai_report_id"],
        ownerId=row["owner_user_id"],
        revision=row["revision"],
        content=DoctorContent.model_validate(row["working_content"]),
        savedAt=row["updated_at"],
    )


def _edit_map(content: DoctorContent, ai: ReportContent):
    allowed = {statement.id for statement in ai.statements}
    edits = {}
    for edit in content.edits:
        if edit.statementId not in allowed or edit.statementId in edits:
            _http(422, "VALIDATION_ERROR")
        edits[edit.statementId] = edit.replacement
    effective = []
    for statement in ai.statements:
        if statement.id not in edits:
            effective.append(
                EffectiveStatement(
                    statementId=statement.id,
                    text=statement.text,
                    origin="AI_GENERATED",
                    evidenceIds=statement.evidenceIds,
                )
            )
            continue
        replacement = edits[statement.id]
        if replacement is not None:
            effective.append(
                EffectiveStatement(
                    statementId=statement.id,
                    text=replacement,
                    origin="DOCTOR_AUTHORED",
                    evidenceIds=[],
                )
            )
    return effective


def _summary(
    row, current_id, connection: Connection, case_id: UUID
) -> ConfirmedSummary:
    ai = _ai_row(connection, case_id, row["ai_report_id"])
    return ConfirmedSummary(
        id=row["id"],
        version=row["version"],
        aiReportId=row["ai_report_id"],
        confirmedBy=row["confirmed_by"],
        confirmedAt=row["confirmed_at"],
        isCurrent=row["id"] == current_id,
        source=_source_state(connection, case_id, ai),
    )


def _detail(row, current_id, connection: Connection, case_id: UUID) -> ConfirmedDetail:
    content = row["content_snapshot"]
    summary = _summary(row, current_id, connection, case_id)
    return ConfirmedDetail(
        summary=summary,
        doctorName=connection.scalar(
            select(User.__table__.c.display_name).where(
                User.__table__.c.id == summary.confirmedBy
            )
        ),
        draftId=row["draft_id"],
        draftRevision=row["draft_revision"],
        content=DoctorContent.model_validate(content["doctorContent"]),
        statements=[
            EffectiveStatement.model_validate(item) for item in content["statements"]
        ],
        schemaVersion=row["schema_version"],
    )


def _confirmed_current_id(connection: Connection, case_id: UUID):
    return connection.scalar(
        select(_CURRENT.c.confirmed_report_id).where(_CURRENT.c.case_id == case_id)
    )


def _confirmed_row(connection: Connection, case_id: UUID, report_id: UUID):
    row = (
        connection.execute(
            select(_VERSIONS).where(
                _VERSIONS.c.case_id == case_id, _VERSIONS.c.id == report_id
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        _http(404, "NOT_FOUND")
    return row


def workspace(
    auth: RequestAuthorization,
    case_id: UUID,
    *,
    selected_ai_report_id: UUID | None = None,
) -> DoctorWorkspace:
    with _read(auth, case_id) as (connection, access):
        current_ai_id = _current_ai_id(connection, case_id)
        selected_id = (
            selected_ai_report_id
            if selected_ai_report_id is not None
            else current_ai_id
        )
        source = None
        draft = None
        if selected_id is not None:
            ai = _ai_row(connection, case_id, selected_id)
            source = _source_state(connection, case_id, ai)
            if access.actor.role is Role.DOCTOR:
                row = (
                    connection.execute(
                        select(_DRAFTS).where(
                            _DRAFTS.c.case_id == case_id,
                            _DRAFTS.c.ai_report_id == selected_id,
                            _DRAFTS.c.owner_user_id == access.actor.user_id,
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                draft = _draft(row) if row is not None else None
        current_id = _confirmed_current_id(connection, case_id)
        current_row = (
            _confirmed_row(connection, case_id, current_id) if current_id else None
        )
        summary = (
            _summary(current_row, current_id, connection, case_id)
            if current_row
            else None
        )
    return DoctorWorkspace(
        selectedSource=source,
        currentConfirmed=summary,
        ownDraft=draft,
        canEdit=access.actor.role is Role.DOCTOR,
    )


def _receipt(connection, key, digest):
    row = (
        connection.execute(
            select(_RECEIPTS).where(
                _RECEIPTS.c.actor_user_id == key.actor_user_id,
                _RECEIPTS.c.case_id == key.case_id,
                _RECEIPTS.c.operation == key.operation,
                _RECEIPTS.c.target_key == key.target_key,
                _RECEIPTS.c.idempotency_key == key.idempotency_key,
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is not None and row["request_digest"] != digest:
        _http(409, "IDEMPOTENCY_KEY_CONFLICT")
    return row


def _key(actor_id, case_id, operation, ai_report_id, idempotency_key):
    return mutation_receipt_key(
        actor_user_id=actor_id,
        case_id=case_id,
        operation=operation,
        target_key=str(ai_report_id),
        idempotency_key=idempotency_key,
    )


def _record_receipt(connection, *, key, digest, resource_id, revision, status, now):
    connection.execute(
        _RECEIPTS.insert().values(
            actor_user_id=key.actor_user_id,
            case_id=key.case_id,
            operation=key.operation,
            target_key=key.target_key,
            idempotency_key=key.idempotency_key,
            request_digest=digest,
            resource_id=resource_id,
            committed_revision=revision,
            status_code=status,
            created_at=now,
        )
    )


def _draft_row(connection, case_id, ai_report_id, actor_id):
    return (
        connection.execute(
            select(_DRAFTS)
            .where(
                _DRAFTS.c.case_id == case_id,
                _DRAFTS.c.ai_report_id == ai_report_id,
                _DRAFTS.c.owner_user_id == actor_id,
            )
            .with_for_update()
        )
        .mappings()
        .one_or_none()
    )


def save_draft(
    auth: RequestAuthorization,
    case_id: UUID,
    ai_report_id: UUID,
    payload: DraftWrite,
    request: Request,
    idempotency_key: str,
) -> Draft:
    try:
        with authorized_consultation_mutation(auth, request, case_id) as (
            mutation,
            access,
        ):
            connection, actor = mutation.connection, mutation.actor
            ai = _ai_row(connection, case_id, ai_report_id)
            ai_content = ReportContent.model_validate(ai["content"])
            _edit_map(payload.content, ai_content)
            key = _key(
                actor.user_id, case_id, "SAVE_DRAFT", ai_report_id, idempotency_key
            )
            digest = canonical_request_digest(payload)
            receipt = _receipt(connection, key, digest)
            if receipt:
                row = (
                    connection.execute(
                        select(_DRAFTS).where(_DRAFTS.c.id == receipt["resource_id"])
                    )
                    .mappings()
                    .one_or_none()
                )
                if row is None:
                    _http(503, "SERVICE_UNAVAILABLE")
                auth.record_mutation_activity(mutation)
                return _draft(row)
            current = _draft_row(connection, case_id, ai_report_id, actor.user_id)
            actual_revision = current["revision"] if current else 0
            if payload.expectedRevision != actual_revision:
                _http(409, "DOCTOR_DRAFT_CHANGED")
            now = auth.service.clock()
            if current is None:
                draft_id, revision = uuid4(), 1
                row = (
                    connection.execute(
                        _DRAFTS.insert()
                        .values(
                            id=draft_id,
                            case_id=case_id,
                            ai_report_id=ai_report_id,
                            owner_user_id=actor.user_id,
                            revision=revision,
                            schema_version=1,
                            working_content=payload.content.model_dump(mode="json"),
                            created_at=now,
                            updated_at=now,
                        )
                        .returning(*_DRAFTS.c)
                    )
                    .mappings()
                    .one()
                )
            else:
                revision = actual_revision + 1
                row = (
                    connection.execute(
                        update(_DRAFTS)
                        .where(_DRAFTS.c.id == current["id"])
                        .values(
                            revision=revision,
                            working_content=payload.content.model_dump(mode="json"),
                            updated_at=now,
                        )
                        .returning(*_DRAFTS.c)
                    )
                    .mappings()
                    .one()
                )
            _record_receipt(
                connection,
                key=key,
                digest=digest,
                resource_id=row["id"],
                revision=revision,
                status=200,
                now=now,
            )
            write_audit(
                connection,
                action="DOCTOR_REPORT_DRAFT_SAVED",
                outcome="SUCCESS",
                occurred_at=now,
                actor_user_id=actor.user_id,
                case_id=case_id,
            )
            auth.record_mutation_activity(mutation)
        return _draft(row)
    except HTTPException:
        raise
    except (AuditWriteError, SQLAlchemyError):
        _http(503, "SERVICE_UNAVAILABLE")


def _confirm_conflicts(connection, case_id, ai, current_id):
    if _current_ai_id(connection, case_id) != ai["id"]:
        _http(409, "DOCTOR_REPORT_SOURCE_STALE")
    snapshot = project_sources(connection, case_id)
    if (
        ai["source_fingerprint"] != source_fingerprint(snapshot)
        or (ai["generator_id"], ai["generator_version"])
        != (_GENERATOR.id, _GENERATOR.version)
        or not source_readiness(snapshot, _GENERATOR).canGenerate
    ):
        _http(409, "DOCTOR_REPORT_SOURCE_STALE")
    return snapshot


def confirm(
    auth: RequestAuthorization,
    case_id: UUID,
    ai_report_id: UUID,
    payload: ConfirmWrite,
    request: Request,
    idempotency_key: str,
) -> ConfirmedDetail:
    try:
        with authorized_consultation_mutation(auth, request, case_id) as (
            mutation,
            access,
        ):
            connection, actor = mutation.connection, mutation.actor
            ai = _ai_row(connection, case_id, ai_report_id)
            key = _key(
                actor.user_id, case_id, "CONFIRM_REPORT", ai_report_id, idempotency_key
            )
            digest = canonical_request_digest(payload)
            receipt = _receipt(connection, key, digest)
            if receipt:
                row = _confirmed_row(connection, case_id, receipt["resource_id"])
                auth.record_mutation_activity(mutation)
                return _detail(
                    row, _confirmed_current_id(connection, case_id), connection, case_id
                )
            current_id = _confirmed_current_id(connection, case_id)
            if payload.expectedCurrentConfirmedReportId != current_id:
                _http(409, "CONFIRMED_CURRENT_CHANGED")
            draft = _draft_row(connection, case_id, ai_report_id, actor.user_id)
            if draft is None or draft["revision"] != payload.expectedDraftRevision:
                _http(409, "DOCTOR_DRAFT_CHANGED")
            _confirm_conflicts(connection, case_id, ai, current_id)
            already = (
                connection.execute(
                    select(_VERSIONS).where(
                        _VERSIONS.c.draft_id == draft["id"],
                        _VERSIONS.c.draft_revision == draft["revision"],
                    )
                )
                .mappings()
                .one_or_none()
            )
            if already is not None:
                _http(409, "DOCTOR_DRAFT_CHANGED")
            ai_content = ReportContent.model_validate(ai["content"])
            doctor_content = DoctorContent.model_validate(draft["working_content"])
            if ai["source_snapshot"]["medicalRecord"]["provenance"][
                "state"
            ] == "partial" and not (
                payload.partialReviewed and (doctor_content.notes or "").strip()
            ):
                _http(409, "PARTIAL_REVIEW_REQUIRED")
            effective = _edit_map(doctor_content, ai_content)
            now = auth.service.clock()
            version = connection.scalar(
                select(func.coalesce(func.max(_VERSIONS.c.version), 0) + 1).where(
                    _VERSIONS.c.case_id == case_id
                )
            )
            confirmed_id = uuid4()
            content_snapshot = {
                "aiContent": ai_content.model_dump(mode="json"),
                "doctorContent": doctor_content.model_dump(mode="json"),
                "statements": [
                    item.model_dump(mode="json", by_alias=True) for item in effective
                ],
                "sourceSnapshot": SourceSnapshot.model_validate(
                    ai["source_snapshot"]
                ).model_dump(mode="json", by_alias=True),
                "sourceFingerprint": ai["source_fingerprint"],
                "generator": {
                    "id": ai["generator_id"],
                    "version": ai["generator_version"],
                },
            }
            row = (
                connection.execute(
                    _VERSIONS.insert()
                    .values(
                        id=confirmed_id,
                        case_id=case_id,
                        version=version,
                        ai_report_id=ai_report_id,
                        draft_id=draft["id"],
                        draft_revision=draft["revision"],
                        confirmed_by=actor.user_id,
                        confirmed_at=now,
                        schema_version=_SNAPSHOT_VERSION,
                        content_snapshot=content_snapshot,
                    )
                    .returning(*_VERSIONS.c)
                )
                .mappings()
                .one()
            )
            pointer = insert(_CURRENT).values(
                case_id=case_id, confirmed_report_id=confirmed_id
            )
            connection.execute(
                pointer.on_conflict_do_update(
                    index_elements=[_CURRENT.c.case_id],
                    set_={"confirmed_report_id": confirmed_id},
                )
            )
            _record_receipt(
                connection,
                key=key,
                digest=digest,
                resource_id=confirmed_id,
                revision=version,
                status=201,
                now=now,
            )
            write_audit(
                connection,
                action="DOCTOR_REPORT_CONFIRMED",
                outcome="SUCCESS",
                occurred_at=now,
                actor_user_id=actor.user_id,
                case_id=case_id,
            )
            auth.record_mutation_activity(mutation)
            response = _detail(row, confirmed_id, connection, case_id)
        return response
    except HTTPException:
        raise
    except (AuditWriteError, SQLAlchemyError):
        _http(503, "SERVICE_UNAVAILABLE")


def history(
    auth: RequestAuthorization, case_id: UUID, *, before_version: int | None, limit: int
) -> ConfirmedHistory:
    with _read(auth, case_id) as (connection, _):
        current_id = _confirmed_current_id(connection, case_id)
        query = select(_VERSIONS).where(_VERSIONS.c.case_id == case_id)
        if before_version is not None:
            query = query.where(_VERSIONS.c.version < before_version)
        rows = (
            connection.execute(
                query.order_by(_VERSIONS.c.version.desc()).limit(limit + 1)
            )
            .mappings()
            .all()
        )
        items = [_summary(row, current_id, connection, case_id) for row in rows[:limit]]
    return ConfirmedHistory(
        items=items,
        nextBeforeVersion=rows[limit - 1]["version"] if len(rows) > limit else None,
    )


def get_confirmed(
    auth: RequestAuthorization, case_id: UUID, confirmed_report_id: UUID
) -> ConfirmedDetail:
    with _read(auth, case_id) as (connection, _):
        row = _confirmed_row(connection, case_id, confirmed_report_id)
        current_id = _confirmed_current_id(connection, case_id)
        detail = _detail(row, current_id, connection, case_id)
    return detail


def _export_projection(
    connection: Connection, case_id: UUID, confirmed_report_id: UUID
) -> ConfirmedReportExportProjection:
    row = _confirmed_row(connection, case_id, confirmed_report_id)
    current_id = _confirmed_current_id(connection, case_id)
    detail = _detail(row, current_id, connection, case_id)
    snapshot = row["content_snapshot"]
    generator_meta = snapshot.get("generator") or {}
    original = snapshot.get("aiContent") or {}
    return ConfirmedReportExportProjection(
        facts=snapshot.get("sourceSnapshot", {})
        .get("medicalRecord", {})
        .get("facts", []),
        doctorName=detail.doctorName,
        groups={s["id"]: s["group"] for s in original.get("statements", [])},
        gaps={g["group"]: g["reason"] for g in original.get("gaps", [])},
        caseId=case_id,
        detail=detail,
        generatorId=generator_meta.get("id"),
        generatorVersion=generator_meta.get("version"),
        sourceFingerprint=snapshot.get("sourceFingerprint"),
    )


def export_confirmed(
    auth: RequestAuthorization,
    case_id: UUID,
    confirmed_report_id: UUID,
    format: ExportFormat,
) -> bytes:
    """Render outside DB locks and release bytes only after re-checking access and audit."""
    try:
        with auth.service.engine.connect().execution_options(
            isolation_level="REPEATABLE READ"
        ) as connection:
            require_doctor_case(auth, connection, case_id)
            projection = _export_projection(connection, case_id, confirmed_report_id)
        data = DEFAULT_CONFIRMED_REPORT_RENDERER.render(projection, format)

        with authorized_case_mutation(auth, case_id) as (mutation, _):
            if mutation.actor.role is not Role.DOCTOR:
                _http(403, "ACCESS_DENIED")
            connection = mutation.connection
            if (
                _export_projection(connection, case_id, confirmed_report_id)
                != projection
            ):
                _http(409, "CONFIRMED_EXPORT_CHANGED")
            write_audit(
                connection,
                action="DOCTOR_REPORT_EXPORTED",
                outcome="SUCCESS",
                occurred_at=auth.service.clock(),
                actor_user_id=mutation.actor.user_id,
                case_id=case_id,
            )
            auth.record_mutation_activity(mutation)
        return data
    except HTTPException:
        raise
    except (ReportExportError, ValidationError):
        _http(503, "REPORT_EXPORT_FAILED")
    except (AuditWriteError, SQLAlchemyError):
        _http(503, "SERVICE_UNAVAILABLE")


__all__ = [
    "confirm",
    "export_confirmed",
    "get_confirmed",
    "history",
    "save_draft",
    "workspace",
]
