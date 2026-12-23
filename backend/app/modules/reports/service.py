"""Transactional publication and authorized projections for preliminary reports."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection, RowMapping
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException

from app.db.report_models import ReportCurrent, ReportVersion
from app.modules.audit.service import AuditWriteError, warn_audit_failure, write_audit
from app.modules.authorization.dependencies import Permission, RequestAuthorization
from app.modules.documents.storage import PrivateStorage
from app.modules.reports.authorization import (
    authorized_report_mutation,
    require_report_case,
)
from app.modules.reports.export import (
    DEFAULT_REPORT_RENDERER,
    PrintableReport,
    ReportExportError,
    clinical_rows,
)
from app.modules.reports.generator import DEFAULT_REPORT_GENERATOR, NoValidSourceError
from app.modules.reports.schemas import (
    Evidence,
    ExportFormat,
    GenerateRequest,
    Generator,
    History,
    ReportContent,
    ReportDetail,
    ReportDocument,
    ReportGenerator,
    ReportSummary,
    SourceSnapshot,
    Workspace,
)
from app.modules.reports.sources import (
    project_sources,
    source_fingerprint,
    source_readiness,
)
from app.modules.xray.storage import XrayStorage

_VERSIONS = ReportVersion.__table__
_CURRENT = ReportCurrent.__table__
_UNIQUE_SOURCE = "uq_report_versions_source_generator"


def _current(connection: Connection, case_id: UUID) -> UUID | None:
    return connection.scalar(
        select(_CURRENT.c.report_id).where(_CURRENT.c.case_id == case_id)
    )


def _version(connection: Connection, case_id: UUID, report_id: UUID) -> RowMapping:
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
        raise HTTPException(404, "NOT_FOUND")
    return row


def _audit_failure(
    auth: RequestAuthorization, action: str, error: HTTPException
) -> None:
    if error.status_code == 401 or error.detail == "SERVICE_UNAVAILABLE":
        # The auth guard logs its own denials. A failed commit ACK has unknown outcome.
        return
    denied = error.status_code in {403, 404}
    action = "REPORT_ACCESS_DENIED" if denied else action
    try:
        actor = auth.require(Permission.ACCOUNT)
        with auth.service.engine.begin() as connection:
            write_audit(
                connection,
                action=action,
                outcome="DENIED" if denied else "FAILURE",
                occurred_at=auth.service.clock(),
                actor_user_id=actor.user_id,
            )
    except (HTTPException, AuditWriteError, SQLAlchemyError):
        warn_audit_failure(action=action)


@contextmanager
def _read(auth: RequestAuthorization, case_id: UUID) -> Iterator[Connection]:
    try:
        with auth.service.engine.connect().execution_options(
            isolation_level="REPEATABLE READ"
        ) as connection:
            require_report_case(auth, connection, case_id)
            yield connection
        auth.record_successful_activity(Permission.ACCOUNT)
    except HTTPException as error:
        if error.status_code in {403, 404}:
            _audit_failure(auth, "REPORT_ACCESS_DENIED", error)
        raise


def _summary(row, current_id, fingerprint, generator) -> ReportSummary:
    saved_generator = Generator(
        id=row["generator_id"], version=row["generator_version"]
    )
    return ReportSummary(
        id=row["id"],
        version=row["version"],
        createdAt=row["created_at"],
        status="preliminary_mock",
        isCurrent=row["id"] == current_id,
        stale=row["source_fingerprint"] != fingerprint,
        generator=saved_generator,
        generatorChanged=saved_generator != generator,
    )


def _available(storage, resource_id: UUID | None, matches: bool) -> bool:
    if not matches or resource_id is None:
        return False
    try:
        return storage.from_environment().has_content(resource_id)
    except HTTPException:
        return False


def _detail(
    row, current_id: UUID | None, snapshot: SourceSnapshot, generator: Generator
) -> ReportDetail:
    old = SourceSnapshot.model_validate(row["source_snapshot"])
    content = ReportContent.model_validate(row["content"])
    medical = snapshot.medicalRecord
    xray = snapshot.xray
    previous_medical = old.medicalRecord
    previous_xray = old.xray
    evidence_kinds = {item.kind for item in content.evidence}
    medical_available = "citation" in evidence_kinds and _available(
        PrivateStorage,
        medical.provenance.resourceId,
        medical.provenance.resourceId == previous_medical.provenance.resourceId
        and medical.documentDigest == previous_medical.documentDigest,
    )
    xray_available = "xray" in evidence_kinds and _available(
        XrayStorage,
        xray.provenance.resourceId,
        xray.provenance.resourceId == previous_xray.provenance.resourceId
        and xray.provenance.attemptId == previous_xray.provenance.attemptId
        and xray.imageDigest == previous_xray.imageDigest,
    )
    summary = _summary(row, current_id, source_fingerprint(snapshot), generator)
    return ReportDetail(
        clinicalRows=clinical_rows(content.statements, previous_medical.facts),
        isCurrent=summary.isCurrent,
        stale=summary.stale,
        generatorChanged=summary.generatorChanged,
        report=ReportDocument(
            **summary.model_dump(exclude={"isCurrent", "stale", "generatorChanged"}),
            caseId=old.caseId,
            schemaVersion=old.schemaVersion,
            warning=content.warning,
            statements=content.statements,
            gaps=content.gaps,
            checklist=content.checklist,
            provenance=[previous_medical.provenance, previous_xray.provenance],
            evidence=[
                Evidence(
                    **item.model_dump(),
                    availability="available"
                    if (
                        medical_available if item.kind == "citation" else xray_available
                    )
                    else "unavailable",
                )
                for item in content.evidence
            ],
        ),
    )


def workspace(auth: RequestAuthorization, case_id: UUID) -> Workspace:
    identity = DEFAULT_REPORT_GENERATOR.identity
    with _read(auth, case_id) as connection:
        snapshot = project_sources(connection, case_id)
        current_id = _current(connection, case_id)
        current = (
            _summary(
                _version(connection, case_id, current_id),
                current_id,
                source_fingerprint(snapshot),
                identity,
            )
            if current_id
            else None
        )
    return Workspace(readiness=source_readiness(snapshot, identity), current=current)


def history(
    auth: RequestAuthorization, case_id: UUID, *, before_version: int | None, limit: int
) -> History:
    identity = DEFAULT_REPORT_GENERATOR.identity
    with _read(auth, case_id) as connection:
        fingerprint = source_fingerprint(project_sources(connection, case_id))
        current_id = _current(connection, case_id)
        query = select(
            _VERSIONS.c.id,
            _VERSIONS.c.version,
            _VERSIONS.c.created_at,
            _VERSIONS.c.source_fingerprint,
            _VERSIONS.c.generator_id,
            _VERSIONS.c.generator_version,
        ).where(_VERSIONS.c.case_id == case_id)
        if before_version is not None:
            query = query.where(_VERSIONS.c.version < before_version)
        rows = (
            connection.execute(
                query.order_by(_VERSIONS.c.version.desc()).limit(limit + 1)
            )
            .mappings()
            .all()
        )
    return History(
        items=[
            _summary(row, current_id, fingerprint, identity) for row in rows[:limit]
        ],
        nextBeforeVersion=rows[limit - 1]["version"] if len(rows) > limit else None,
    )


def get_version(
    auth: RequestAuthorization, case_id: UUID, report_id: UUID
) -> ReportDetail:
    with _read(auth, case_id) as connection:
        row = _version(connection, case_id, report_id)
        current_id = _current(connection, case_id)
        snapshot = project_sources(connection, case_id)
    return _detail(row, current_id, snapshot, DEFAULT_REPORT_GENERATOR.identity)


def _prepare(connection, case_id, request, identity):
    snapshot = project_sources(connection, case_id)
    readiness = source_readiness(snapshot, identity)
    if request.sourceToken != readiness.sourceToken:
        raise HTTPException(409, "REPORT_SOURCE_CHANGED")
    fingerprint = source_fingerprint(snapshot)
    row = (
        connection.execute(
            select(_VERSIONS).where(
                _VERSIONS.c.case_id == case_id,
                _VERSIONS.c.source_fingerprint == fingerprint,
                _VERSIONS.c.generator_id == identity.id,
                _VERSIONS.c.generator_version == identity.version,
            )
        )
        .mappings()
        .one_or_none()
    )
    current_id = _current(connection, case_id)
    if row is not None and row["id"] == current_id:
        return snapshot, fingerprint, row, current_id
    if request.expectedCurrentReportId != current_id:
        raise HTTPException(409, "REPORT_CURRENT_CHANGED")
    if not readiness.canGenerate:
        raise NoValidSourceError("REPORT_NO_VALID_SOURCE")
    return snapshot, fingerprint, row, current_id


def _publish(auth, case_id, request, generator, content):
    # A constraint race rolls back the savepoint and lets the next transaction
    # re-evaluate the same request rather than assuming the competing outcome.
    for attempt in range(2):
        with authorized_report_mutation(auth, case_id) as (mutation, _):
            connection = mutation.connection
            identity = generator.identity.model_copy()
            snapshot, fingerprint, row, current_id = _prepare(
                connection, case_id, request, identity
            )
            created = row is None
            if created:
                if content is None:
                    raise HTTPException(503, "REPORT_UNAVAILABLE")
                version = connection.scalar(
                    select(func.coalesce(func.max(_VERSIONS.c.version), 0) + 1).where(
                        _VERSIONS.c.case_id == case_id
                    )
                )
                try:
                    with connection.begin_nested():
                        row = (
                            connection.execute(
                                _VERSIONS.insert()
                                .values(
                                    id=uuid4(),
                                    case_id=case_id,
                                    version=version,
                                    generator_id=identity.id,
                                    generator_version=identity.version,
                                    source_fingerprint=fingerprint,
                                    schema_version=snapshot.schemaVersion,
                                    source_snapshot=snapshot.model_dump(mode="json"),
                                    content=content.model_dump(mode="json"),
                                    created_by=mutation.actor.user_id,
                                    created_at=auth.service.clock(),
                                )
                                .returning(*_VERSIONS.c)
                            )
                            .mappings()
                            .one()
                        )
                except IntegrityError as error:
                    if (
                        not attempt
                        and getattr(
                            getattr(error.orig, "diag", None), "constraint_name", None
                        )
                        == _UNIQUE_SOURCE
                    ):
                        continue
                    raise
            report_id = row["id"]
            if report_id != current_id:
                pointer = insert(_CURRENT).values(case_id=case_id, report_id=report_id)
                connection.execute(
                    pointer.on_conflict_do_update(
                        index_elements=[_CURRENT.c.case_id],
                        set_={"report_id": report_id},
                    )
                )
            write_audit(
                connection,
                action="REPORT_REGENERATE"
                if current_id is not None
                else "REPORT_GENERATE",
                outcome="SUCCESS",
                occurred_at=auth.service.clock(),
                actor_user_id=mutation.actor.user_id,
                case_id=case_id,
                report_version_id=report_id,
            )
            auth.record_mutation_activity(mutation)
        return _detail(row, report_id, snapshot, identity), created
    raise HTTPException(503, "SERVICE_UNAVAILABLE")


def generate(
    auth: RequestAuthorization,
    case_id: UUID,
    request: GenerateRequest,
    *,
    generator: ReportGenerator = DEFAULT_REPORT_GENERATOR,
) -> tuple[ReportDetail, bool]:
    action = (
        "REPORT_GENERATE"
        if request.expectedCurrentReportId is None
        else "REPORT_REGENERATE"
    )
    try:
        with authorized_report_mutation(auth, case_id) as (mutation, _):
            snapshot, _, row, _ = _prepare(
                mutation.connection, case_id, request, generator.identity
            )
        content = None
        if row is None:
            try:
                content = generator.generate(snapshot)
            except NoValidSourceError:
                raise
            except Exception:
                raise HTTPException(503, "REPORT_UNAVAILABLE") from None
        return _publish(auth, case_id, request, generator, content)
    except NoValidSourceError:
        error = HTTPException(409, "REPORT_NO_VALID_SOURCE")
        _audit_failure(auth, action, error)
        raise error from None
    except HTTPException as error:
        _audit_failure(auth, action, error)
        raise


def _export_projection(
    connection: Connection, case_id: UUID, report_id: UUID
) -> ReportDocument:
    row = _version(connection, case_id, report_id)
    snapshot = project_sources(connection, case_id)
    report = _detail(row, None, snapshot, DEFAULT_REPORT_GENERATOR.identity).report
    return PrintableReport(
        **report.model_dump(), facts=row["source_snapshot"]["medicalRecord"]["facts"]
    )


def export_version(
    auth: RequestAuthorization, case_id: UUID, report_id: UUID, format: ExportFormat
) -> bytes:
    """Render outside DB locks and release bytes only after authorization and audit commit."""
    try:
        with auth.service.engine.connect().execution_options(
            isolation_level="REPEATABLE READ"
        ) as connection:
            require_report_case(auth, connection, case_id, export=True)
            projection = _export_projection(connection, case_id, report_id)
        try:
            data = DEFAULT_REPORT_RENDERER.render(projection, format)
        except (ReportExportError, ValidationError):
            raise HTTPException(503, "REPORT_EXPORT_FAILED") from None

        with authorized_report_mutation(auth, case_id) as (mutation, _):
            connection = mutation.connection
            if _export_projection(connection, case_id, report_id) != projection:
                raise HTTPException(409, "REPORT_EXPORT_CHANGED")
            write_audit(
                connection,
                action="REPORT_EXPORT",
                outcome="SUCCESS",
                occurred_at=auth.service.clock(),
                actor_user_id=mutation.actor.user_id,
                case_id=case_id,
                report_version_id=report_id,
            )
            auth.record_mutation_activity(mutation)
        return data
    except HTTPException as error:
        _audit_failure(auth, "REPORT_EXPORT", error)
        raise
