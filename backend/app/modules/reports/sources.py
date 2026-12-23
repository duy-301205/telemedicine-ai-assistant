"""Project committed source rows into report inputs without touching upstream workflows."""

import hashlib
import json
from datetime import UTC, datetime
from unicodedata import normalize
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.engine import Connection, RowMapping
from starlette.exceptions import HTTPException

from app.db.medical_record_models import MedicalCase, MedicalDocument, MedicalExtraction
from app.db.xray_models import XrayAnalysis, XrayImage
from app.modules.authorization.dependencies import RequestAuthorization
from app.modules.reports.authorization import require_report_case
from app.modules.reports.schemas import (
    Citation,
    Generator,
    MedicalFact,
    MedicalSourceSnapshot,
    SourceProvenance,
    SourceReadiness,
    SourceSnapshot,
    XrayEvidence,
    XraySourceSnapshot,
)
from app.modules.xray.schemas import Succeeded

_CASE = MedicalCase.__table__
_DOCUMENT = MedicalDocument.__table__
_EXTRACTION = MedicalExtraction.__table__
_IMAGE = XrayImage.__table__
_ANALYSIS = XrayAnalysis.__table__
_GROUPS = (
    ("symptoms", "symptoms"),
    ("medical_history", "medical_history"),
    ("medications", "medications"),
    ("allergies", "allergies"),
    ("test_times", "lab_test_times"),
)

_SOURCE_ROWS = select(
    _DOCUMENT.c.id.label("document_id"),
    _DOCUMENT.c.page_count,
    _DOCUMENT.c.content_sha256.label("document_digest"),
    _EXTRACTION.c.status.label("extraction_status"),
    _EXTRACTION.c.source.label("extraction_provider"),
    _EXTRACTION.c.pipeline_key.label("extraction_pipeline_key"),
    _EXTRACTION.c.updated_at.label("extraction_updated"),
    _EXTRACTION.c.groups,
    _EXTRACTION.c.last_attempt,
    _IMAGE.c.id.label("image_id"),
    _IMAGE.c.stored_sha256.label("image_digest"),
    _ANALYSIS.c.status.label("analysis_status"),
    _ANALYSIS.c.attempt_id,
    _ANALYSIS.c.started_at,
    _ANALYSIS.c.finished_at,
    _ANALYSIS.c.provider_id,
    _ANALYSIS.c.provider_version,
    _ANALYSIS.c.predictions,
).select_from(
    _CASE.outerjoin(_DOCUMENT, _DOCUMENT.c.case_id == _CASE.c.id)
    .outerjoin(_EXTRACTION, _EXTRACTION.c.document_id == _DOCUMENT.c.id)
    .outerjoin(_IMAGE, _IMAGE.c.case_id == _CASE.c.id)
    .outerjoin(_ANALYSIS, _ANALYSIS.c.image_id == _IMAGE.c.id)
)


def _source_state(resource_id, persisted):
    if resource_id is None:
        return "missing"
    return {"succeeded": "valid", None: "not_processed"}.get(persisted, persisted)


def _medical(row: RowMapping) -> MedicalSourceSnapshot:
    ident = row["document_id"]
    state = _source_state(ident, row["extraction_status"])
    facts = []
    groups = row["groups"]
    incomplete = []
    pages = []
    missing = False
    attempt = row.get("last_attempt") or {}
    if (
        state == "failed"
        and row["extraction_provider"] == "gemini"
        and attempt.get("partial")
    ):
        from app.modules.extraction.router import ExtractionAttempt

        partial = ExtractionAttempt.model_validate(attempt).partial
        if partial and attempt["pipeline_key"] == row["extraction_pipeline_key"]:
            groups = partial.groups.model_dump(mode="json", exclude_none=True)
            incomplete = [
                target
                for key, target in _GROUPS
                if getattr(partial.group_status, key) in ("partial", "unverified")
            ]
            pages = [issue.page for issue in partial.page_issues]
            if any(page > row["page_count"] for page in pages):
                raise ValueError("Invalid partial page")
            missing = partial.missing_pages
            for key in groups:
                groups[key] = [
                    item
                    for item in groups[key]
                    if not (item.get("metadata") or {}).get("warning_codes")
                ]
            if any(groups.values()):
                state = "partial"
            else:
                incomplete, pages, missing = [], [], False
    if state in ("valid", "partial"):
        if set(groups) != {source for source, _ in _GROUPS}:
            raise ValueError("Invalid persisted extraction groups.")
        for source, target in _GROUPS:
            if not isinstance(groups[source], list):
                raise ValueError("Invalid persisted extraction group.")
            for item in groups[source]:
                citations = []
                for ref in [item["citation"], *item.get("additional_citations", [])]:
                    citation = Citation(
                        documentId=ref["document_id"],
                        page=ref["page"],
                        sourceText=ref["source_text"],
                        sourceType=ref.get("source_type", "native"),
                        rect=ref["rect"],
                    )
                    if (
                        citation.page > row["page_count"]
                        or citation.documentId != ident
                    ):
                        raise ValueError("Citation is outside the captured document.")
                    citations.append(citation)
                facts.append(
                    MedicalFact(
                        metadata=item.get("metadata"),
                        group=target,
                        value=item["value"],
                        citation=citations[0],
                        additional_citations=citations[1:],
                    )
                )
    return MedicalSourceSnapshot(
        provenance=SourceProvenance(
            kind="medical_record",
            state=state,
            resourceId=ident,
            attemptId=None,
            resultUpdatedAt=row["extraction_updated"],
            providerId=row["extraction_provider"],
            providerVersion=(
                row["extraction_pipeline_key"]
                if row["extraction_provider"] == "gemini"
                else None
            ),
        ),
        documentDigest=row["document_digest"],
        facts=facts,
        incompleteGroups=incomplete,
        affectedPages=pages,
        missingPages=missing,
    )


def _xray(row: RowMapping) -> XraySourceSnapshot:
    ident = row["image_id"]
    attempt = row["attempt_id"]
    state = _source_state(ident, row["analysis_status"])
    predictions = []
    if state == "valid":
        result = Succeeded(
            imageId=ident,
            status="succeeded",
            provider={
                "kind": "mock",
                "id": row["provider_id"],
                "version": row["provider_version"],
            },
            processedAt=row["finished_at"],
            predictions=row["predictions"],
        )
        predictions = [
            XrayEvidence(
                imageId=ident,
                attemptId=attempt,
                **prediction.model_dump(),
            )
            for prediction in sorted(
                result.predictions,
                key=lambda item: (
                    "Cardiomegaly",
                    "Pleural Effusion",
                    "Lung Opacity",
                ).index(item.label),
            )
        ]
    return XraySourceSnapshot(
        provenance=SourceProvenance(
            kind="xray",
            state=state,
            resourceId=ident,
            attemptId=attempt,
            resultUpdatedAt=row["finished_at"],
            providerId=row["provider_id"],
            providerVersion=row["provider_version"],
        ),
        imageDigest=row["image_digest"],
        startedAt=row["started_at"],
        predictions=predictions,
    )


def project_sources(connection: Connection, case_id: UUID) -> SourceSnapshot:
    """Read one SQL snapshot. The caller must already have scoped this case.

    Mutation callers use the connection from authorized_report_mutation so the
    identity and case locks cover the source read.
    """
    row = (
        connection.execute(_SOURCE_ROWS.where(_CASE.c.id == case_id))
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(404, detail="NOT_FOUND")
    try:
        return SourceSnapshot(
            caseId=case_id,
            schemaVersion=1,
            medicalRecord=_medical(row),
            xray=_xray(row),
        )
    except (KeyError, TypeError, ValueError):
        # Stored data can contain sensitive values, including in validation errors.
        raise HTTPException(503, detail="REPORT_UNAVAILABLE") from None


def read_source_snapshot(
    authorization: RequestAuthorization, connection: Connection, case_id: UUID
) -> SourceSnapshot:
    """Authorize a workspace read before reading its case-scoped source snapshot."""
    case = require_report_case(authorization, connection, case_id)
    return project_sources(connection, case["id"])


def _canonical(value):
    if isinstance(value, dict):
        return {key: _canonical(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_canonical(item) for item in value]
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat(timespec="microseconds")
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, str):
        return normalize("NFC", value)
    if isinstance(value, float) and value == 0:
        return 0.0
    return value


def _digest(value) -> str:
    data = json.dumps(
        _canonical(value),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def source_fingerprint(snapshot: SourceSnapshot) -> str:
    return _digest(snapshot.model_dump())


def source_readiness(snapshot: SourceSnapshot, generator: Generator) -> SourceReadiness:
    medical = snapshot.medicalRecord.provenance.state
    xray = snapshot.xray.provenance.state
    return SourceReadiness(
        medicalRecord=medical,
        xray=xray,
        canGenerate=medical in ("valid", "partial") or xray == "valid",
        sourceToken=_digest(
            {
                "sourceFingerprint": source_fingerprint(snapshot),
                "generator": generator.model_dump(),
            }
        ),
        generator=generator,
    )
