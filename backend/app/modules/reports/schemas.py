"""Shared report DTOs and the generator/export interfaces."""

from collections.abc import Sequence
from typing import Annotated, Literal, Protocol, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    StrictBool,
    StringConstraints,
    model_validator,
)

from app.modules.extraction.details import ItemMetadata

SourceState = Literal[
    "missing",
    "not_processed",
    "in_progress",
    "no_fixture",
    "failed",
    "valid",
    "partial",
]
MedicalGroup = Literal[
    "symptoms", "medical_history", "medications", "allergies", "lab_test_times"
]
ReportGroup = MedicalGroup | Literal["xray"]
GapReason = Literal[
    "missing",
    "not_processed",
    "in_progress",
    "no_fixture",
    "failed",
    "not_in_source",
    "unverified",
]
Label = Literal["Cardiomegaly", "Pleural Effusion", "Lung Opacity"]
NonEmpty = Annotated[str, StringConstraints(min_length=1)]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Unit = Annotated[float, Field(ge=0, le=1, strict=True)]
Extent = Annotated[float, Field(gt=0, le=1, strict=True)]


class ReportModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Generator(ReportModel):
    id: str
    version: str


class SourceReadiness(ReportModel):
    medicalRecord: SourceState
    xray: SourceState
    canGenerate: StrictBool
    sourceToken: Digest
    generator: Generator

    @model_validator(mode="after")
    def check_readiness(self) -> Self:
        if self.xray == "partial" or self.canGenerate != (
            self.medicalRecord in ("valid", "partial") or self.xray == "valid"
        ):
            raise ValueError("Readiness is inconsistent with source states.")
        return self


class SourceProvenance(ReportModel):
    kind: Literal["medical_record", "xray"]
    state: SourceState
    resourceId: UUID | None
    attemptId: UUID | None
    resultUpdatedAt: AwareDatetime | None
    providerId: str | None
    providerVersion: str | None


class GenerateRequest(ReportModel):
    sourceToken: Digest
    expectedCurrentReportId: UUID | None


class NormalizedBox(ReportModel):
    left: Unit
    top: Unit
    right: Unit
    bottom: Unit

    @model_validator(mode="after")
    def check_area(self) -> Self:
        if self.left >= self.right or self.top >= self.bottom:
            raise ValueError("Citation must have a positive area.")
        return self


class Citation(ReportModel):
    documentId: UUID
    page: Annotated[int, Field(ge=1, strict=True)]
    sourceText: NonEmpty
    sourceType: Literal["native", "ocr"] = Field(
        default="native", exclude_if=lambda v: v == "native"
    )
    rect: NormalizedBox


class Roi(ReportModel):
    id: NonEmpty
    x: Unit
    y: Unit
    width: Extent
    height: Extent

    @model_validator(mode="after")
    def check_bounds(self) -> Self:
        if self.x + self.width > 1 or self.y + self.height > 1:
            raise ValueError("ROI extends outside the original image.")
        return self


class XrayEvidence(ReportModel):
    imageId: UUID
    attemptId: UUID
    label: Label
    score: Unit
    rois: list[Roi]


class EvidenceReference(ReportModel):
    id: str
    kind: Literal["citation", "xray"]
    citation: Citation | None
    xray: XrayEvidence | None

    @model_validator(mode="after")
    def check_payload(self) -> Self:
        if (self.citation is not None) != (self.kind == "citation") or (
            self.xray is not None
        ) != (self.kind == "xray"):
            raise ValueError("Evidence payload must match its kind.")
        return self


class Evidence(EvidenceReference):
    availability: Literal["available", "unavailable"]


class ReportStatement(ReportModel):
    id: str
    group: ReportGroup
    text: str
    evidenceIds: Annotated[list[str], Field(min_length=1)]

    @model_validator(mode="after")
    def check_unique_evidence(self) -> Self:
        if len(self.evidenceIds) != len(set(self.evidenceIds)):
            raise ValueError("Evidence IDs must be unique within each statement.")
        return self


class Gap(ReportModel):
    group: ReportGroup
    reason: GapReason


class ChecklistItem(ReportModel):
    id: str
    text: str
    reason: GapReason


class MedicalFact(ReportModel):
    metadata: ItemMetadata | None = Field(default=None, exclude_if=lambda v: v is None)
    group: MedicalGroup
    value: NonEmpty
    citation: Citation | None
    additional_citations: list[Citation] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )

    @model_validator(mode="after")
    def linked(self) -> Self:
        if any(
            self.citation is None or c.documentId != self.citation.documentId
            for c in self.additional_citations
        ):
            raise ValueError("Unlinked citation")
        return self


class MedicalSourceSnapshot(ReportModel):
    provenance: SourceProvenance
    documentDigest: Digest | None
    facts: list[MedicalFact]
    incompleteGroups: list[MedicalGroup] = Field(
        default_factory=list, exclude_if=lambda v: not v
    )
    affectedPages: list[int] = Field(default_factory=list, exclude_if=lambda v: not v)
    missingPages: bool = Field(default=False, exclude_if=lambda v: not v)

    @model_validator(mode="after")
    def check_source(self) -> Self:
        source = self.provenance
        if source.kind != "medical_record" or source.attemptId is not None:
            raise ValueError("Invalid medical record provenance.")
        if (source.resourceId is None) != (self.documentDigest is None):
            raise ValueError("Document identity and digest must be supplied together.")
        if source.state == "valid" and source.resourceId is None:
            raise ValueError("Valid medical results require a document.")
        if source.state == "partial":
            if (
                not self.incompleteGroups
                or not self.facts
                or any(
                    f.citation is None or (f.metadata and f.metadata.warning_codes)
                    for f in self.facts
                )
            ):
                raise ValueError(
                    "Partial snapshots require grounded facts and explicit gaps"
                )
        elif self.incompleteGroups or self.affectedPages or self.missingPages:
            raise ValueError("Unexpected partial metadata")
        if self.facts and (
            source.state not in ("valid", "partial") or source.resourceId is None
        ):
            raise ValueError("Medical facts require a valid document source.")
        if any(
            fact.citation is not None and fact.citation.documentId != source.resourceId
            for fact in self.facts
        ):
            raise ValueError("Citation must reference the captured document.")
        return self


class XraySourceSnapshot(ReportModel):
    provenance: SourceProvenance
    imageDigest: Digest | None
    startedAt: AwareDatetime | None
    predictions: list[XrayEvidence]

    @model_validator(mode="after")
    def check_source(self) -> Self:
        source = self.provenance
        if source.kind != "xray":
            raise ValueError("Invalid X-ray provenance.")
        if (source.resourceId is None) != (self.imageDigest is None):
            raise ValueError("Image identity and digest must be supplied together.")
        if source.state == "partial":
            raise ValueError("Unexpected partial X-ray")
        if source.state != "valid":
            if self.predictions:
                raise ValueError("Predictions require a valid X-ray result.")
            return self
        if source.resourceId is None or source.attemptId is None:
            raise ValueError(
                "Valid X-ray results require an image and analysis attempt."
            )
        if (
            len(self.predictions) != 3
            or len({item.label for item in self.predictions}) != 3
        ):
            raise ValueError("A valid X-ray result must contain all three labels.")
        if any(
            item.imageId != source.resourceId or item.attemptId != source.attemptId
            for item in self.predictions
        ):
            raise ValueError(
                "Predictions must reference the captured image and attempt."
            )
        return self


class SourceSnapshot(ReportModel):
    caseId: UUID
    schemaVersion: PositiveInt
    medicalRecord: MedicalSourceSnapshot
    xray: XraySourceSnapshot


def _check_evidence(
    statements: Sequence[ReportStatement], evidence: Sequence[EvidenceReference]
) -> None:
    ids = {item.id for item in evidence}
    if len(ids) != len(evidence):
        raise ValueError("Evidence IDs must be unique within a report.")
    if any(not ids.issuperset(statement.evidenceIds) for statement in statements):
        raise ValueError("Statements must reference evidence from the same report.")


class ReportContent(ReportModel):
    warning: str
    statements: list[ReportStatement]
    gaps: list[Gap]
    checklist: list[ChecklistItem]
    evidence: list[EvidenceReference]

    @model_validator(mode="after")
    def check_evidence(self) -> Self:
        _check_evidence(self.statements, self.evidence)
        return self


class ReportVersionMetadata(ReportModel):
    id: UUID
    version: PositiveInt
    createdAt: AwareDatetime
    status: Literal["preliminary_mock"]
    generator: Generator


class ReportViewState(ReportModel):
    isCurrent: StrictBool
    stale: StrictBool
    generatorChanged: StrictBool


class ReportSummary(ReportVersionMetadata, ReportViewState):
    pass


class Workspace(ReportModel):
    readiness: SourceReadiness
    current: ReportSummary | None


class History(ReportModel):
    items: list[ReportSummary]
    nextBeforeVersion: PositiveInt | None


class ReportDocument(ReportVersionMetadata):
    caseId: UUID
    schemaVersion: PositiveInt
    warning: str
    provenance: Annotated[list[SourceProvenance], Field(min_length=2, max_length=2)]
    statements: list[ReportStatement]
    gaps: list[Gap]
    checklist: list[ChecklistItem]
    evidence: list[Evidence]

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if {item.kind for item in self.provenance} != {"medical_record", "xray"}:
            raise ValueError("Exactly one provenance entry is required per source.")
        _check_evidence(self.statements, self.evidence)
        return self


class ClinicalRow(ReportModel):
    statementIds: list[str]
    cells: dict[str, str]


class ReportDetail(ReportViewState):
    clinicalRows: list[ClinicalRow] = Field(default_factory=list)
    report: ReportDocument


class Error(ReportModel):
    code: str
    message: str


# Both formats use the same authorized wire projection.
ExportProjection = ReportDocument
ExportFormat = Literal["pdf", "json"]


class ReportGenerator(Protocol):
    @property
    def identity(self) -> Generator: ...

    def generate(self, snapshot: SourceSnapshot) -> ReportContent: ...


class ReportRenderer(Protocol):
    def render(self, projection: ExportProjection, format: ExportFormat) -> bytes: ...
