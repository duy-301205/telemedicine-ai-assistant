import hashlib
import io
import json
import math
import os
from datetime import datetime
from threading import Lock
from typing import Any
from uuid import UUID

from pypdf import PdfReader
from pypdf.errors import PyPdfError
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection, RowMapping
from starlette.exceptions import HTTPException

from app.core.extraction_config import (
    ExtractionConfig,
    ExtractionConfigurationError,
    load_extraction_config,
)
from app.db.medical_record_models import MedicalDocument, MedicalExtraction
from app.modules.authorization.dependencies import Permission, RequestAuthorization
from app.modules.cases.authorization import authorized_case_mutation
from app.modules.documents import service as documents_service
from app.modules.documents.storage import PrivateStorage
from app.modules.extraction.details import ItemMetadata
from app.modules.extraction.provider import (
    ExtractionConfigError,
    ExtractionDocument,
    ExtractionProvider,
    ExtractionQuotaError,
    ExtractionResult,
    ExtractionTimeoutError,
    ExtractionUnavailableError,
    GeminiRealExtractionProvider,
    InvalidExtractionError,
    MockExtractionProvider,
    UnsupportedDocumentError,
    UnverifiedSourceError,
    compute_pipeline_key,
    get_extraction_provider,
)

GROUP_KEYS = (
    "symptoms",
    "medical_history",
    "medications",
    "allergies",
    "test_times",
)
_RECT_KEYS = frozenset({"left", "top", "right", "bottom"})
_DOCUMENTS = MedicalDocument.__table__
_EXTRACTIONS = MedicalExtraction.__table__
_DEFAULT_PROVIDER = MockExtractionProvider()
_REAL_INFERENCE_LOCK = Lock()

_NON_RETRYABLE_ERRORS = frozenset(
    {
        "INVALID_EXTRACTION",
        "EXTRACTION_CONFIG",
        "EXTRACTION_QUOTA",
        "UNSUPPORTED_DOCUMENT",
        "UNVERIFIED_SOURCE",
    }
)


def _empty_groups() -> dict[str, list[dict[str, Any]]]:
    return {key: [] for key in GROUP_KEYS}


def _normalize_text(value: str) -> str:
    return " ".join(value.split())


def _extract_page_texts(content: bytes, page_count: int) -> list[str]:
    try:
        with PdfReader(io.BytesIO(content), strict=True) as reader:
            if len(reader.pages) != page_count:
                raise InvalidExtractionError("PDF page count mismatch")
            return [_normalize_text(page.extract_text() or "") for page in reader.pages]
    except (PyPdfError, ValueError, TypeError) as exc:
        raise InvalidExtractionError(
            "PDF could not be read for citation check"
        ) from exc


def _validate_rect(raw_rect: Any) -> dict[str, float]:
    if not isinstance(raw_rect, dict) or set(raw_rect) != _RECT_KEYS:
        raise InvalidExtractionError("Citation rect must contain left/top/right/bottom")
    parsed: dict[str, float] = {}
    for key in ("left", "top", "right", "bottom"):
        val = raw_rect[key]
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise InvalidExtractionError("Citation rect coordinate must be numeric")
        fval = float(val)
        if not math.isfinite(fval) or not 0.0 <= fval <= 1.0:
            raise InvalidExtractionError(
                "Citation rect coordinate out of [0, 1] bounds"
            )
        parsed[key] = fval
    if not (parsed["left"] < parsed["right"] and parsed["top"] < parsed["bottom"]):
        raise InvalidExtractionError(
            "Citation rect must have left < right and top < bottom"
        )
    return parsed


def _validate_citation(
    raw_citation: Any,
    document_id: UUID,
    page_count: int,
    page_texts: list[str],
    *,
    require_contiguous_page_text: bool = True,
) -> dict[str, Any]:
    if not isinstance(raw_citation, dict):
        raise InvalidExtractionError("Citation must be an object")
    allowed = {"document_id", "page", "rect", "source_text"}
    required = {"page", "rect", "source_text"}
    if (
        not required.issubset(raw_citation)
        or not set(raw_citation).issubset(allowed | {"source_type"})
        or raw_citation.get("source_type", "native") not in ("native", "ocr")
        or (require_contiguous_page_text and "source_type" in raw_citation)
    ):
        raise InvalidExtractionError("Citation keys do not match schema")

    if "document_id" in raw_citation:
        try:
            ref_id = UUID(str(raw_citation["document_id"]))
        except ValueError as exc:
            raise InvalidExtractionError("Invalid citation document_id") from exc
        if ref_id != document_id:
            raise InvalidExtractionError("Citation document_id mismatch")

    page = raw_citation["page"]
    if (
        isinstance(page, bool)
        or not isinstance(page, int)
        or not 1 <= page <= page_count
    ):
        raise InvalidExtractionError("Citation page out of range")

    rect = _validate_rect(raw_citation["rect"])
    source_text = raw_citation["source_text"]
    if not isinstance(source_text, str) or not source_text.strip():
        raise InvalidExtractionError("Citation source_text must be a non-empty string")

    page_text = page_texts[page - 1]
    normalized_source = _normalize_text(source_text)
    if page_text:
        if require_contiguous_page_text:
            if normalized_source not in page_text:
                raise InvalidExtractionError(
                    "Citation source_text not found on target page"
                )
        elif not all(token in page_text for token in normalized_source.split()):
            raise InvalidExtractionError(
                "Citation source_text not found on target page"
            )

    return {
        "document_id": str(document_id),
        "page": page,
        "rect": rect,
        "source_text": source_text,
        **({"source_type": "ocr"} if raw_citation.get("source_type") == "ocr" else {}),
    }


def _validate_result(
    result: ExtractionResult,
    document_id: UUID,
    page_count: int,
    content: bytes,
    *,
    partial_result=False,
) -> dict[str, list[dict[str, Any]]] | None:
    if result.source not in {"mock", "gemini"}:
        raise InvalidExtractionError("Unsupported extraction source")
    if result.outcome == "no_fixture":
        if result.source != "mock":
            raise InvalidExtractionError("no_fixture is only supported for mock")
        if result.groups is not None:
            if not isinstance(result.groups, dict) or set(result.groups) != set(
                GROUP_KEYS
            ):
                raise InvalidExtractionError("no_fixture groups must be empty")
            if any(result.groups[key] != [] for key in GROUP_KEYS):
                raise InvalidExtractionError("no_fixture groups must have 0 items")
        return None
    if result.outcome != "succeeded":
        raise InvalidExtractionError("Unsupported extraction outcome")

    groups = result.groups
    if not isinstance(groups, dict) or set(groups) != set(GROUP_KEYS):
        raise InvalidExtractionError(
            "Extraction groups must contain all 5 required keys"
        )

    # FR17 native and OCR regions were grounded independently against the same
    # document. A native-only text pass cannot validate a mixed-page OCR span.
    regions = result.verified_regions if result.source == "gemini" else None
    if regions is not None:
        digest = hashlib.sha256(content).hexdigest()
        page_texts = [""] * page_count
    else:
        page_texts = _extract_page_texts(content, page_count)
    normalized: dict[str, list[dict[str, Any]]] = {}
    for key in GROUP_KEYS:
        raw_items = groups[key]
        if not isinstance(raw_items, list):
            raise InvalidExtractionError("Group items must be a list")
        validated_items: list[dict[str, Any]] = []
        for item in raw_items:
            if not isinstance(item, dict) or set(item) - {
                "additional_citations",
                "metadata",
            } != {
                "value",
                "citation",
            }:
                raise InvalidExtractionError(
                    "ExtractedItem must contain value and citation"
                )
            value = item["value"]
            if not isinstance(value, str) or not value.strip():
                raise InvalidExtractionError("ExtractedItem value must be non-empty")
            citation = _validate_citation(
                item["citation"],
                document_id,
                page_count,
                page_texts,
                require_contiguous_page_text=(result.source == "mock"),
            )
            extra = item.get("additional_citations", [])
            if not isinstance(extra, list):
                raise InvalidExtractionError("Invalid citation list")
            checked = {"value": value, "citation": citation}
            if "metadata" in item:
                try:
                    details = ItemMetadata.model_validate(item["metadata"])
                except ValueError:
                    raise InvalidExtractionError("Invalid item metadata") from None
                if (
                    result.source != "gemini"
                    or (details.warning_codes and not partial_result)
                    or (key == "medications") != (details.status is not None)
                    or (key == "test_times") != (details.event is not None)
                ):
                    raise InvalidExtractionError("Inconsistent item metadata")
                checked["metadata"] = details.model_dump()
            if extra:
                checked["additional_citations"] = [
                    _validate_citation(
                        c,
                        document_id,
                        page_count,
                        page_texts,
                        require_contiguous_page_text=result.source == "mock",
                    )
                    for c in extra
                ]
            if regions is not None:
                for ref in [citation, *checked.get("additional_citations", [])]:
                    if (
                        json.dumps([digest, page_count, ref], sort_keys=True)
                        not in regions
                    ):
                        raise InvalidExtractionError("Unverified source region")
            validated_items.append(checked)
        normalized[key] = validated_items
    return normalized


def _configured_context() -> tuple[str, str | None]:
    raw_provider = os.environ.get("MEDICAL_RECORD_AI_PROVIDER", "mock")
    if raw_provider == "mock":
        return "mock", None
    if raw_provider == "gemini":
        try:
            config = load_extraction_config()
            return "gemini", compute_pipeline_key(config)
        except ExtractionConfigurationError:
            return "gemini", None
    return "mock", None


def _provenance_payload(row: RowMapping) -> dict[str, Any]:
    meta = row["metadata_json"] if isinstance(row["metadata_json"], dict) else {}
    return {
        "provider": row["source"],
        "pipeline_key": row["pipeline_key"],
        "model": meta.get("model"),
        "prompt_version": meta.get("prompt_version"),
    }


def _format_row(
    document_id: UUID,
    row: RowMapping | None,
    *,
    configured_source: str | None = None,
    configured_pipeline_key: str | None = None,
) -> dict[str, Any]:
    if configured_source is None:
        configured_source, configured_pipeline_key = _configured_context()

    if row is None:
        return {
            "document_id": document_id,
            "source": configured_source,
            "status": "not_started",
        }

    status = row["status"]
    source = row["source"]
    if status == "succeeded":
        payload: dict[str, Any] = {
            "document_id": document_id,
            "source": source,
            "status": "succeeded",
            "groups": row["groups"],
        }
    elif status == "no_fixture":
        payload = {
            "document_id": document_id,
            "source": source,
            "status": "no_fixture",
            "groups": _empty_groups(),
        }
    else:
        error_code = row["error_code"]
        payload = {
            "document_id": document_id,
            "source": source,
            "status": "failed",
            "error": {
                "code": error_code,
                "retryable": error_code not in _NON_RETRYABLE_ERRORS,
            },
        }

    config_changed = configured_source != source
    stale = bool(
        source == "gemini"
        and configured_source == "gemini"
        and configured_pipeline_key is not None
        and row["pipeline_key"] != configured_pipeline_key
    )
    last_attempt = row["last_attempt"]
    if (
        status == "failed"
        and source == "gemini"
        and (last_attempt or {}).get("partial")
    ):
        payload["status"] = "partial"
    has_separate_attempt_error = (
        isinstance(last_attempt, dict)
        and status in {"succeeded", "no_fixture"}
        and last_attempt.get("status") == "failed"
    )
    include_real_meta = (
        source == "gemini" or config_changed or stale or has_separate_attempt_error
    )

    if config_changed:
        payload["configured_source"] = configured_source
        payload["configuration_changed"] = True
    if include_real_meta:
        payload["stale"] = stale
        payload["provenance"] = _provenance_payload(row)
        if isinstance(last_attempt, dict):
            payload["last_attempt"] = last_attempt
    return payload


def _build_attempt(
    *,
    source: str,
    status: str,
    error_code: str | None,
    pipeline_key: str | None,
    model: str | None,
    prompt_version: str | None,
    attempted_at: datetime,
) -> dict[str, Any]:
    return {
        "source": source,
        "status": status,
        "error_code": error_code,
        "pipeline_key": pipeline_key,
        "model": model,
        "prompt_version": prompt_version,
        "attempted_at": attempted_at.isoformat(),
    }


def _upsert_extraction(
    connection: Connection,
    *,
    document_id: UUID,
    source: str,
    status: str,
    groups: dict[str, Any] | None,
    error_code: str | None,
    updated_at: datetime,
    pipeline_key: str | None = None,
    metadata_json: dict[str, Any] | None = None,
    last_attempt: dict[str, Any] | None = None,
) -> RowMapping:
    stmt = pg_insert(_EXTRACTIONS).values(
        document_id=document_id,
        source=source,
        status=status,
        groups=groups,
        error_code=error_code,
        updated_at=updated_at,
        pipeline_key=pipeline_key,
        metadata_json=metadata_json,
        last_attempt=last_attempt,
    )
    upsert = stmt.on_conflict_do_update(
        index_elements=[_EXTRACTIONS.c.document_id],
        set_={
            "source": stmt.excluded.source,
            "status": stmt.excluded.status,
            "groups": stmt.excluded.groups,
            "error_code": stmt.excluded.error_code,
            "updated_at": stmt.excluded.updated_at,
            "pipeline_key": stmt.excluded.pipeline_key,
            "metadata_json": stmt.excluded.metadata_json,
            "last_attempt": stmt.excluded.last_attempt,
        },
    ).returning(_EXTRACTIONS)
    return connection.execute(upsert).mappings().one()


def _update_last_attempt_only(
    connection: Connection,
    *,
    document_id: UUID,
    last_attempt: dict[str, Any],
) -> RowMapping:
    stmt = (
        update(_EXTRACTIONS)
        .where(_EXTRACTIONS.c.document_id == document_id)
        .values(last_attempt=last_attempt)
        .returning(_EXTRACTIONS)
    )
    return connection.execute(stmt).mappings().one()


def _row_snapshot(row: RowMapping | None) -> tuple[Any, ...] | None:
    if row is None:
        return None
    return (
        row["source"],
        row["status"],
        row["pipeline_key"],
        row["updated_at"],
    )


def get_extraction(
    auth: RequestAuthorization, case_id: UUID, document_id: UUID
) -> dict[str, Any]:
    documents_service.require_document(auth, case_id, document_id)
    with auth.service.engine.connect() as connection:
        row = (
            connection.execute(
                select(_EXTRACTIONS).where(_EXTRACTIONS.c.document_id == document_id)
            )
            .mappings()
            .one_or_none()
        )
    auth.record_successful_activity(Permission.ACCOUNT)
    return _format_row(document_id, row)


def _resolve_active_provider(
    injected: ExtractionProvider | None,
) -> tuple[str, ExtractionConfig | None, ExtractionProvider, str | None]:
    if injected is not None:
        if isinstance(injected, GeminiRealExtractionProvider):
            return "gemini", injected._config, injected, injected.pipeline_key
        return "mock", None, injected, None

    raw_provider = os.environ.get("MEDICAL_RECORD_AI_PROVIDER", "mock")
    if raw_provider == "mock":
        return "mock", None, _DEFAULT_PROVIDER, None
    if raw_provider != "gemini":
        raise HTTPException(503, detail="EXTRACTION_CONFIG")

    if os.environ.get("AUTH_WORKERS", "1") != "1":
        raise HTTPException(503, detail="EXTRACTION_CONFIG")

    try:
        config, resolved = get_extraction_provider()
    except ExtractionConfigError:
        raise HTTPException(503, detail="EXTRACTION_CONFIG") from None

    assert isinstance(resolved, GeminiRealExtractionProvider)
    return "gemini", config, resolved, resolved.pipeline_key


def _map_exception_to_error(exc: Exception) -> tuple[int, str]:
    if isinstance(exc, HTTPException):
        if exc.status_code == 503 and exc.detail == "STORAGE_UNAVAILABLE":
            return 503, "STORAGE_UNAVAILABLE"
        raise exc
    if isinstance(exc, UnsupportedDocumentError):
        return 422, "UNSUPPORTED_DOCUMENT"
    if isinstance(exc, ExtractionTimeoutError):
        return 503, "EXTRACTION_TIMEOUT"
    if isinstance(exc, ExtractionConfigError):
        return 503, "EXTRACTION_CONFIG"
    if isinstance(exc, ExtractionQuotaError):
        return 503, "EXTRACTION_QUOTA"
    if isinstance(exc, ExtractionUnavailableError):
        return 503, "EXTRACTION_UNAVAILABLE"
    if isinstance(exc, UnverifiedSourceError):
        return 500, "UNVERIFIED_SOURCE"
    if isinstance(exc, InvalidExtractionError):
        return 500, "INVALID_EXTRACTION"
    return 500, "INVALID_EXTRACTION"


def _persist_mock(
    auth: RequestAuthorization,
    case_id: UUID,
    document_id: UUID,
    active_provider: ExtractionProvider,
) -> dict[str, Any]:
    pending_error: HTTPException | None = None
    response_payload: dict[str, Any] | None = None

    with authorized_case_mutation(auth, case_id) as (mutation, _case):
        connection = mutation.connection
        document = (
            connection.execute(
                select(_DOCUMENTS).where(
                    _DOCUMENTS.c.id == document_id,
                    _DOCUMENTS.c.case_id == case_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if document is None:
            raise HTTPException(404, detail="NOT_FOUND")

        existing = (
            connection.execute(
                select(_EXTRACTIONS)
                .where(_EXTRACTIONS.c.document_id == document_id)
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if (
            existing is not None
            and existing["status"] in ("succeeded", "no_fixture")
            and existing["source"] == "mock"
        ):
            auth.record_mutation_activity(mutation)
            return _format_row(
                document_id,
                existing,
                configured_source="mock",
                configured_pipeline_key=None,
            )

        now = auth.service.clock()
        try:
            content = documents_service.read_document_bytes(
                PrivateStorage.from_environment(), document
            )
            result = active_provider.extract(
                ExtractionDocument(
                    document_id=document["id"],
                    content_sha256=document["content_sha256"],
                    page_count=document["page_count"],
                    content=content,
                )
            )
            validated_groups = _validate_result(
                result, document["id"], document["page_count"], content
            )
            saved = _upsert_extraction(
                connection,
                document_id=document_id,
                source="mock",
                status=result.outcome,
                groups=validated_groups,
                error_code=None,
                updated_at=now,
                pipeline_key=None,
                metadata_json=None,
                last_attempt=_build_attempt(
                    source="mock",
                    status=result.outcome,
                    error_code=None,
                    pipeline_key=None,
                    model=None,
                    prompt_version=None,
                    attempted_at=now,
                ),
            )
            auth.record_mutation_activity(mutation)
            response_payload = _format_row(
                document_id,
                saved,
                configured_source="mock",
                configured_pipeline_key=None,
            )
        except Exception as exc:
            status_code, error_code = _map_exception_to_error(exc)
            attempt = _build_attempt(
                source="mock",
                status="failed",
                error_code=error_code,
                pipeline_key=None,
                model=None,
                prompt_version=None,
                attempted_at=now,
            )
            if existing is not None and existing["status"] in (
                "succeeded",
                "no_fixture",
            ):
                _update_last_attempt_only(
                    connection, document_id=document_id, last_attempt=attempt
                )
            else:
                _upsert_extraction(
                    connection,
                    document_id=document_id,
                    source="mock",
                    status="failed",
                    groups=None,
                    error_code=error_code,
                    updated_at=now,
                    pipeline_key=None,
                    metadata_json=None,
                    last_attempt=attempt,
                )
            auth.record_mutation_activity(mutation)
            pending_error = HTTPException(status_code, detail=error_code)

    if pending_error is not None:
        raise pending_error
    assert response_payload is not None
    return response_payload


def process_extraction(
    auth: RequestAuthorization,
    case_id: UUID,
    document_id: UUID,
    *,
    provider: ExtractionProvider | None = None,
) -> dict[str, Any]:
    active_source, active_config, active_provider, active_pipeline_key = (
        _resolve_active_provider(provider)
    )
    if active_source == "mock":
        return _persist_mock(auth, case_id, document_id, active_provider)

    assert isinstance(active_provider, GeminiRealExtractionProvider)
    assert active_pipeline_key is not None
    configured_model = active_config.model if active_config else None

    # Transaction 1: authorize, check cache/reuse, and capture row snapshot.
    with authorized_case_mutation(auth, case_id) as (mutation, _case):
        connection = mutation.connection
        document = (
            connection.execute(
                select(_DOCUMENTS).where(
                    _DOCUMENTS.c.id == document_id,
                    _DOCUMENTS.c.case_id == case_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if document is None:
            raise HTTPException(404, detail="NOT_FOUND")
        doc_snapshot = dict(document)
        existing = (
            connection.execute(
                select(_EXTRACTIONS)
                .where(_EXTRACTIONS.c.document_id == document_id)
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if (
            existing is not None
            and existing["status"] == "succeeded"
            and existing["source"] == "gemini"
            and existing["pipeline_key"] == active_pipeline_key
        ):
            auth.record_mutation_activity(mutation)
            return _format_row(
                document_id,
                existing,
                configured_source="gemini",
                configured_pipeline_key=active_pipeline_key,
            )
        initial_row_snapshot = _row_snapshot(existing)

    # Outside DB transaction: read verified bytes.
    content: bytes | None = None
    extracted_result: ExtractionResult | None = None
    validated_groups: dict[str, list[dict[str, Any]]] | None = None
    failure: tuple[int, str] | None = None
    partial = None

    try:
        content = documents_service.read_document_bytes(
            PrivateStorage.from_environment(), doc_snapshot
        )
    except Exception as exc:
        failure = _map_exception_to_error(exc)

    if failure is None:
        assert content is not None
        if not _REAL_INFERENCE_LOCK.acquire(blocking=False):
            raise HTTPException(409, detail="EXTRACTION_BUSY")
        try:
            # Re-verify current account/session/role before sending to Gemini.
            auth.require(Permission.ACCOUNT)
            extracted_result = active_provider.extract(
                ExtractionDocument(
                    document_id=doc_snapshot["id"],
                    content_sha256=doc_snapshot["content_sha256"],
                    page_count=doc_snapshot["page_count"],
                    content=content,
                )
            )
            validated_groups = _validate_result(
                extracted_result,
                doc_snapshot["id"],
                doc_snapshot["page_count"],
                content,
            )
        except Exception as exc:
            failure = _map_exception_to_error(exc)
            if isinstance(exc, InvalidExtractionError) and exc.partial:
                try:
                    verified = _validate_result(
                        ExtractionResult(
                            "gemini",
                            "succeeded",
                            exc.partial["groups"],
                            verified_regions=exc.verified_regions,
                        ),
                        document_id,
                        doc_snapshot["page_count"],
                        content,
                        partial_result=True,
                    )
                    from .router import PartialExtraction

                    checked_partial = PartialExtraction.model_validate(
                        {**exc.partial, "groups": verified}
                    )
                    if any(
                        issue.page > doc_snapshot["page_count"]
                        for issue in checked_partial.page_issues
                    ):
                        raise InvalidExtractionError("Invalid issue page")
                    partial = checked_partial.model_dump(mode="json")
                except (InvalidExtractionError, ValueError, KeyError):
                    partial = None
        finally:
            _REAL_INFERENCE_LOCK.release()

    # Transaction 2: re-check access, document digest, and row snapshot before commit.
    pending_error: HTTPException | None = None
    response_payload: dict[str, Any] | None = None

    with authorized_case_mutation(auth, case_id) as (mutation, _case):
        connection = mutation.connection
        fresh_doc = (
            connection.execute(
                select(_DOCUMENTS).where(
                    _DOCUMENTS.c.id == document_id,
                    _DOCUMENTS.c.case_id == case_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if (
            fresh_doc is None
            or fresh_doc["content_sha256"] != doc_snapshot["content_sha256"]
        ):
            raise HTTPException(409, detail="EXTRACTION_STALE")

        current_row = (
            connection.execute(
                select(_EXTRACTIONS)
                .where(_EXTRACTIONS.c.document_id == document_id)
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if _row_snapshot(current_row) != initial_row_snapshot:
            raise HTTPException(409, detail="EXTRACTION_STALE")

        now = auth.service.clock()
        if failure is None:
            assert extracted_result is not None
            attempt = _build_attempt(
                source="gemini",
                status=extracted_result.outcome,
                error_code=None,
                pipeline_key=active_pipeline_key,
                model=configured_model,
                prompt_version=active_provider.prompt_version,
                attempted_at=now,
            )
            saved = _upsert_extraction(
                connection,
                document_id=document_id,
                source="gemini",
                status=extracted_result.outcome,
                groups=validated_groups,
                error_code=None,
                updated_at=now,
                pipeline_key=active_pipeline_key,
                metadata_json=extracted_result.metadata,
                last_attempt=attempt,
            )
            auth.record_mutation_activity(mutation)
            response_payload = _format_row(
                document_id,
                saved,
                configured_source="gemini",
                configured_pipeline_key=active_pipeline_key,
            )
        else:
            status_code, error_code = failure
            attempt = _build_attempt(
                source="gemini",
                status="failed",
                error_code=error_code,
                pipeline_key=active_pipeline_key,
                model=configured_model,
                prompt_version=active_provider.prompt_version,
                attempted_at=now,
            )
            if partial:
                attempt["partial"] = partial
            if current_row is not None and current_row["status"] in (
                "succeeded",
                "no_fixture",
            ):
                saved = _update_last_attempt_only(
                    connection, document_id=document_id, last_attempt=attempt
                )
            else:
                saved = _upsert_extraction(
                    connection,
                    document_id=document_id,
                    source="gemini",
                    status="failed",
                    groups=None,
                    error_code=error_code,
                    updated_at=now,
                    pipeline_key=active_pipeline_key,
                    metadata_json=None,
                    last_attempt=attempt,
                )
            auth.record_mutation_activity(mutation)
            if partial:
                response_payload = _format_row(
                    document_id,
                    saved,
                    configured_source="gemini",
                    configured_pipeline_key=active_pipeline_key,
                )
            else:
                pending_error = HTTPException(status_code, detail=error_code)

    if pending_error is not None:
        raise pending_error
    assert response_payload is not None
    return response_payload
