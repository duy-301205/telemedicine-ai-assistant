from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.modules.authentication.router import RequestAuth, _errors
from app.modules.cases.router import _require_empty_body
from app.modules.extraction import service

router = APIRouter(prefix="/api/medical-record/cases")

ExtractionSource = Literal["mock", "gemini"]
ExtractionErrorCode = Literal[
    "EXTRACTION_UNAVAILABLE",
    "INVALID_EXTRACTION",
    "STORAGE_UNAVAILABLE",
    "EXTRACTION_TIMEOUT",
    "EXTRACTION_CONFIG",
    "EXTRACTION_QUOTA",
    "UNSUPPORTED_DOCUMENT",
    "UNVERIFIED_SOURCE",
]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceRect(_StrictModel):
    left: Annotated[float, Field(ge=0.0, le=1.0)]
    top: Annotated[float, Field(ge=0.0, le=1.0)]
    right: Annotated[float, Field(ge=0.0, le=1.0)]
    bottom: Annotated[float, Field(ge=0.0, le=1.0)]


class Citation(_StrictModel):
    document_id: UUID
    page: Annotated[int, Field(ge=1, le=2)]
    rect: SourceRect
    source_text: Annotated[str, Field(min_length=1)]


class ExtractedItem(_StrictModel):
    value: Annotated[str, Field(min_length=1)]
    citation: Citation


class ExtractionGroups(_StrictModel):
    symptoms: list[ExtractedItem]
    medical_history: list[ExtractedItem]
    medications: list[ExtractedItem]
    allergies: list[ExtractedItem]
    test_times: list[ExtractedItem]


class ExtractionEmptyGroups(_StrictModel):
    symptoms: Annotated[list[ExtractedItem], Field(max_length=0)]
    medical_history: Annotated[list[ExtractedItem], Field(max_length=0)]
    medications: Annotated[list[ExtractedItem], Field(max_length=0)]
    allergies: Annotated[list[ExtractedItem], Field(max_length=0)]
    test_times: Annotated[list[ExtractedItem], Field(max_length=0)]


class ExtractionError(_StrictModel):
    code: ExtractionErrorCode
    retryable: bool


class ExtractionProvenance(_StrictModel):
    provider: ExtractionSource | None
    pipeline_key: str | None
    model: str | None
    prompt_version: str | None


class ExtractionAttempt(_StrictModel):
    source: ExtractionSource
    status: Literal["succeeded", "no_fixture", "failed"]
    error_code: str | None
    pipeline_key: str | None
    model: str | None
    prompt_version: str | None
    attempted_at: datetime


class ExtractionNotStarted(_StrictModel):
    document_id: UUID
    source: ExtractionSource
    status: Literal["not_started"]


class ExtractionSuccess(_StrictModel):
    document_id: UUID
    source: ExtractionSource
    status: Literal["succeeded"]
    groups: ExtractionGroups
    configured_source: ExtractionSource | None = None
    configuration_changed: bool | None = None
    stale: bool | None = None
    provenance: ExtractionProvenance | None = None
    last_attempt: ExtractionAttempt | None = None


class ExtractionNoFixture(_StrictModel):
    document_id: UUID
    source: Literal["mock"]
    status: Literal["no_fixture"]
    groups: ExtractionEmptyGroups
    configured_source: ExtractionSource | None = None
    configuration_changed: bool | None = None
    stale: bool | None = None
    provenance: ExtractionProvenance | None = None
    last_attempt: ExtractionAttempt | None = None


class ExtractionFailed(_StrictModel):
    document_id: UUID
    source: ExtractionSource
    status: Literal["failed"]
    error: ExtractionError
    configured_source: ExtractionSource | None = None
    configuration_changed: bool | None = None
    stale: bool | None = None
    provenance: ExtractionProvenance | None = None
    last_attempt: ExtractionAttempt | None = None


ExtractionResponse = (
    ExtractionNotStarted | ExtractionSuccess | ExtractionNoFixture | ExtractionFailed
)
ProcessExtractionResponse = ExtractionSuccess | ExtractionNoFixture


@router.get(
    "/{caseId}/documents/{documentId}/extraction",
    operation_id="getExtraction",
    response_model=ExtractionResponse,
    response_model_exclude_none=True,
    responses=_errors(401, 403, 404, 422, 500, 503),
)
def get_extraction(caseId: UUID, documentId: UUID, auth: RequestAuth):
    return service.get_extraction(auth, caseId, documentId)


@router.post(
    "/{caseId}/documents/{documentId}/extraction",
    operation_id="processExtraction",
    response_model=ProcessExtractionResponse,
    response_model_exclude_none=True,
    dependencies=[Depends(_require_empty_body)],
    responses=_errors(401, 403, 404, 409, 422, 500, 503),
)
def process_extraction(caseId: UUID, documentId: UUID, auth: RequestAuth):
    return service.process_extraction(auth, caseId, documentId)
