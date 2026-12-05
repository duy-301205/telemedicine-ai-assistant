import io
import math
from typing import Any
from uuid import UUID

from pypdf import PdfReader
from pypdf.errors import PyPdfError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection, RowMapping
from starlette.exceptions import HTTPException

from app.db.medical_record_models import MedicalDocument, MedicalExtraction
from app.modules.authorization.dependencies import Permission, RequestAuthorization
from app.modules.cases.authorization import authorized_case_mutation
from app.modules.documents import service as documents_service
from app.modules.documents.storage import PrivateStorage
from app.modules.extraction.provider import (
    ExtractionDocument,
    ExtractionProvider,
    ExtractionResult,
    ExtractionUnavailableError,
    InvalidExtractionError,
    MockExtractionProvider,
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
) -> dict[str, Any]:
    if not isinstance(raw_citation, dict):
        raise InvalidExtractionError("Citation must be an object")
    allowed = {"document_id", "page", "rect", "source_text"}
    required = {"page", "rect", "source_text"}
    if not required.issubset(raw_citation) or not set(raw_citation).issubset(allowed):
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
    if page_text and _normalize_text(source_text) not in page_text:
        raise InvalidExtractionError("Citation source_text not found on target page")

    return {
        "document_id": str(document_id),
        "page": page,
        "rect": rect,
        "source_text": source_text,
    }


def _validate_result(
    result: ExtractionResult,
    document_id: UUID,
    page_count: int,
    content: bytes,
) -> dict[str, list[dict[str, Any]]] | None:
    if result.source != "mock":
        raise InvalidExtractionError("Unsupported extraction source")
    if result.outcome == "no_fixture":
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

    page_texts = _extract_page_texts(content, page_count)
    normalized: dict[str, list[dict[str, Any]]] = {}
    for key in GROUP_KEYS:
        raw_items = groups[key]
        if not isinstance(raw_items, list):
            raise InvalidExtractionError("Group items must be a list")
        validated_items: list[dict[str, Any]] = []
        for item in raw_items:
            if not isinstance(item, dict) or set(item) != {"value", "citation"}:
                raise InvalidExtractionError(
                    "ExtractedItem must contain value and citation"
                )
            value = item["value"]
            if not isinstance(value, str) or not value.strip():
                raise InvalidExtractionError("ExtractedItem value must be non-empty")
            citation = _validate_citation(
                item["citation"], document_id, page_count, page_texts
            )
            validated_items.append({"value": value, "citation": citation})
        normalized[key] = validated_items
    return normalized


def _format_row(document_id: UUID, row: RowMapping | None) -> dict[str, Any]:
    if row is None:
        return {
            "document_id": document_id,
            "source": "mock",
            "status": "not_started",
        }
    status = row["status"]
    if status == "succeeded":
        return {
            "document_id": document_id,
            "source": row["source"],
            "status": "succeeded",
            "groups": row["groups"],
        }
    if status == "no_fixture":
        return {
            "document_id": document_id,
            "source": row["source"],
            "status": "no_fixture",
            "groups": _empty_groups(),
        }
    error_code = row["error_code"]
    return {
        "document_id": document_id,
        "source": row["source"],
        "status": "failed",
        "error": {
            "code": error_code,
            "retryable": error_code != "INVALID_EXTRACTION",
        },
    }


def _upsert_extraction(
    connection: Connection,
    *,
    document_id: UUID,
    status: str,
    groups: dict[str, Any] | None,
    error_code: str | None,
    updated_at: Any,
) -> RowMapping:
    stmt = pg_insert(_EXTRACTIONS).values(
        document_id=document_id,
        source="mock",
        status=status,
        groups=groups,
        error_code=error_code,
        updated_at=updated_at,
    )
    upsert = stmt.on_conflict_do_update(
        index_elements=[_EXTRACTIONS.c.document_id],
        set_={
            "source": stmt.excluded.source,
            "status": stmt.excluded.status,
            "groups": stmt.excluded.groups,
            "error_code": stmt.excluded.error_code,
            "updated_at": stmt.excluded.updated_at,
        },
    ).returning(_EXTRACTIONS)
    return connection.execute(upsert).mappings().one()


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


def process_extraction(
    auth: RequestAuthorization,
    case_id: UUID,
    document_id: UUID,
    *,
    provider: ExtractionProvider | None = None,
) -> dict[str, Any]:
    active_provider = provider or _DEFAULT_PROVIDER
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
        if existing is not None and existing["status"] in ("succeeded", "no_fixture"):
            auth.record_mutation_activity(mutation)
            return _format_row(document_id, existing)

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
                status=result.outcome,
                groups=validated_groups,
                error_code=None,
                updated_at=now,
            )
            auth.record_mutation_activity(mutation)
            response_payload = _format_row(document_id, saved)
        except HTTPException as exc:
            if exc.status_code == 503 and exc.detail == "STORAGE_UNAVAILABLE":
                _upsert_extraction(
                    connection,
                    document_id=document_id,
                    status="failed",
                    groups=None,
                    error_code="STORAGE_UNAVAILABLE",
                    updated_at=now,
                )
                auth.record_mutation_activity(mutation)
                pending_error = HTTPException(503, detail="STORAGE_UNAVAILABLE")
            else:
                raise
        except ExtractionUnavailableError:
            _upsert_extraction(
                connection,
                document_id=document_id,
                status="failed",
                groups=None,
                error_code="EXTRACTION_UNAVAILABLE",
                updated_at=now,
            )
            auth.record_mutation_activity(mutation)
            pending_error = HTTPException(503, detail="EXTRACTION_UNAVAILABLE")
        except InvalidExtractionError:
            _upsert_extraction(
                connection,
                document_id=document_id,
                status="failed",
                groups=None,
                error_code="INVALID_EXTRACTION",
                updated_at=now,
            )
            auth.record_mutation_activity(mutation)
            pending_error = HTTPException(500, detail="INVALID_EXTRACTION")

    if pending_error is not None:
        raise pending_error
    assert response_payload is not None
    return response_payload
