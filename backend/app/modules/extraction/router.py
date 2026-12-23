from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.authentication.router import RequestAuth, _errors
from app.modules.cases.router import _require_empty_body
from app.modules.extraction import service
from app.modules.extraction.details import ItemMetadata, PageIssue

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
    page: Annotated[int, Field(ge=1)]
    rect: SourceRect
    source_text: Annotated[str, Field(min_length=1)]
    source_type: Literal["native", "ocr"] = Field(
        default="native", exclude_if=lambda v: v == "native"
    )


class ExtractedItem(_StrictModel):
    metadata: ItemMetadata | None = Field(default=None, exclude_if=lambda v: v is None)
    value: Annotated[str, Field(min_length=1)]
    citation: Citation
    additional_citations: list[Citation] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )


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


PartialStatus = Literal["documented", "not_mentioned", "unverified", "partial"]


class PartialGroupStatus(_StrictModel):
    symptoms: PartialStatus
    medical_history: PartialStatus
    medications: PartialStatus
    allergies: PartialStatus
    test_times: PartialStatus


class PartialExtraction(_StrictModel):
    page_issues: list[PageIssue] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )
    missing_pages: bool = Field(default=False, exclude_if=lambda v: not v)
    groups: ExtractionGroups
    group_status: PartialGroupStatus

    @model_validator(mode="after")
    def check_groups(self):
        states = self.group_status.model_dump()
        if (self.page_issues or self.missing_pages) and set(states.values()) - {
            "partial",
            "unverified",
        }:
            raise ValueError("Incomplete coverage requires conservative group states")
        if "partial" not in states.values() and not {"documented", "unverified"} <= set(
            states.values()
        ):
            raise ValueError(
                "Partial result requires both verified and unresolved groups"
            )
        for key, status in states.items():
            if status == "documented" and any(
                i.metadata and i.metadata.warning_codes
                for i in getattr(self.groups, key)
            ):
                raise ValueError("Unresolved warnings require partial status")
            if bool(getattr(self.groups, key)) != (status in {"documented", "partial"}):
                raise ValueError("Partial status does not match group items")
        return self


class ExtractionAttempt(_StrictModel):
    partial: PartialExtraction | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    source: ExtractionSource
    status: Literal["succeeded", "no_fixture", "failed"]
    error_code: str | None
    pipeline_key: str | None
    model: str | None
    prompt_version: str | None
    attempted_at: datetime

    @model_validator(mode="after")
    def check_partial(self):
        if self.partial is not None and (
            self.source != "gemini"
            or self.status != "failed"
            or self.error_code not in {"UNVERIFIED_SOURCE", "INVALID_EXTRACTION"}
        ):
            raise ValueError("Invalid partial attempt")
        return self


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


class ExtractionPartial(ExtractionFailed):
    status: Literal["partial"]
    last_attempt: ExtractionAttempt

    @model_validator(mode="after")
    def require_partial(self):
        if self.last_attempt.partial is None:
            raise ValueError("Missing partial result")
        return self


ExtractionResponse = (
    ExtractionNotStarted
    | ExtractionSuccess
    | ExtractionNoFixture
    | ExtractionFailed
    | ExtractionPartial
)
ProcessExtractionResponse = ExtractionSuccess | ExtractionNoFixture | ExtractionPartial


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
