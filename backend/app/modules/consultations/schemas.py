"""Strict Feature 006 DTOs matching the checked-in OpenAPI contract."""

from typing import Annotated, Literal, TypeAlias
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    field_validator,
)


class ConsultationModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


NonEmpty: TypeAlias = Annotated[StrictStr, Field(min_length=1)]
StatementId: TypeAlias = Annotated[StrictStr, Field(min_length=1, max_length=128)]
StatementText: TypeAlias = Annotated[StrictStr, Field(min_length=1, max_length=4000)]
NoteText: TypeAlias = Annotated[StrictStr, Field(min_length=1, max_length=8000)]
PositiveInt: TypeAlias = Annotated[StrictInt, Field(ge=1)]
NonNegativeInt: TypeAlias = Annotated[StrictInt, Field(ge=0)]
MeetingKey: TypeAlias = Annotated[StrictStr, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
MeetingNumber: TypeAlias = Annotated[StrictStr, Field(pattern=r"^[0-9]{9,11}$")]


def _plain_clinical_text(value: str | None) -> str | None:
    if value is None:
        return None
    if value != value.strip():
        raise ValueError("Text must be trimmed.")
    if any(ord(char) < 32 and char not in "\n\t" for char in value):
        raise ValueError("Control characters are not allowed.")
    return value


class Error(ConsultationModel):
    code: StrictStr
    message: StrictStr


class DoctorEdit(ConsultationModel):
    statementId: StatementId
    replacement: Annotated[StrictStr, Field(min_length=1, max_length=4000)] | None

    @field_validator("replacement")
    @classmethod
    def replacement_is_plain_text(cls, value: str | None) -> str | None:
        return _plain_clinical_text(value)


class DoctorContent(ConsultationModel):
    edits: Annotated[list[DoctorEdit], Field(max_length=200)]
    notes: NoteText | None

    @field_validator("notes")
    @classmethod
    def notes_are_plain_text(cls, value: str | None) -> str | None:
        return _plain_clinical_text(value)


class EffectiveStatement(ConsultationModel):
    statementId: StatementId
    text: StatementText
    origin: Literal["AI_GENERATED", "DOCTOR_AUTHORED"]
    evidenceIds: list[StatementId]


class SourceState(ConsultationModel):
    aiReportId: UUID
    stale: StrictBool
    isCurrent: StrictBool
    generatorChanged: StrictBool
    canConfirm: StrictBool


class Draft(ConsultationModel):
    id: UUID
    aiReportId: UUID
    ownerId: UUID
    revision: PositiveInt
    content: DoctorContent
    savedAt: AwareDatetime


class DraftWrite(ConsultationModel):
    expectedRevision: NonNegativeInt
    content: DoctorContent


class ConfirmWrite(ConsultationModel):
    partialReviewed: StrictBool = Field(default=False, exclude_if=lambda v: not v)
    expectedDraftRevision: PositiveInt
    expectedCurrentConfirmedReportId: UUID | None


class ConfirmedSummary(ConsultationModel):
    id: UUID
    version: PositiveInt
    aiReportId: UUID
    confirmedBy: UUID
    confirmedAt: AwareDatetime
    isCurrent: StrictBool
    source: SourceState


class ConfirmedDetail(ConsultationModel):
    doctorName: str | None = None
    summary: ConfirmedSummary
    draftId: UUID
    draftRevision: PositiveInt
    content: DoctorContent
    statements: list[EffectiveStatement]
    schemaVersion: PositiveInt


class DoctorWorkspace(ConsultationModel):
    selectedSource: SourceState | None
    currentConfirmed: ConfirmedSummary | None
    ownDraft: Draft | None
    canEdit: StrictBool


class ConfirmedHistory(ConsultationModel):
    items: list[ConfirmedSummary]
    nextBeforeVersion: PositiveInt | None


ConsultationState = Literal["PREPARING", "IN_PROGRESS", "COMPLETED"]
MeetingObservation = Literal["UNKNOWN", "WAITING", "RUNNING", "ENDED"]


class ConsultationSummary(ConsultationModel):
    id: UUID
    sequence: PositiveInt
    state: ConsultationState
    createdAt: AwareDatetime
    startedAt: AwareDatetime | None
    completedAt: AwareDatetime | None


class MeetingReadiness(ConsultationModel):
    linked: StrictBool
    observation: MeetingObservation
    observedAt: AwareDatetime | None
    meetingKey: MeetingKey | None


class Outcome(ConsultationModel):
    notes: NoteText | None
    result: NoteText | None
    savedBy: UUID
    savedAt: AwareDatetime

    @field_validator("notes", "result")
    @classmethod
    def outcome_is_plain_text(cls, value: str | None) -> str | None:
        return _plain_clinical_text(value)


class ConsultationDoctor(ConsultationModel):
    summary: ConsultationSummary
    revision: PositiveInt
    hostDoctorId: UUID
    confirmedReport: ConfirmedSummary
    meeting: MeetingReadiness
    outcome: Outcome | None
    canManage: StrictBool
    canRequestJoin: StrictBool


class ConsultationStaff(ConsultationModel):
    summary: ConsultationSummary


ConsultationRead: TypeAlias = ConsultationDoctor | ConsultationStaff


class ConsultationHistory(ConsultationModel):
    items: list[ConsultationRead]
    nextBeforeSequence: PositiveInt | None


class ConsultationCreate(ConsultationModel):
    confirmedReportId: UUID


class PreparationWrite(ConsultationModel):
    expectedRevision: PositiveInt
    confirmedReportId: UUID
    meetingKey: MeetingKey = None  # type: ignore[assignment]


class RevisionWrite(ConsultationModel):
    expectedRevision: PositiveInt


class OutcomeWrite(ConsultationModel):
    expectedRevision: PositiveInt
    notes: NoteText | None
    result: NoteText | None

    @field_validator("notes", "result")
    @classmethod
    def outcome_is_plain_text(cls, value: str | None) -> str | None:
        return _plain_clinical_text(value)


class CompleteWrite(ConsultationModel):
    expectedRevision: PositiveInt
    notes: NoteText | None
    result: NoteText

    @field_validator("notes", "result")
    @classmethod
    def outcome_is_plain_text(cls, value: str | None) -> str | None:
        return _plain_clinical_text(value)


class JoinRequest(ConsultationModel):
    mode: Literal["EMBEDDED", "LINK"]


class ZoomHostJoin(ConsultationModel):
    mode: Literal["EMBEDDED"]
    meetingNumber: MeetingNumber
    signature: Annotated[StrictStr, Field(min_length=1, max_length=4096, repr=False)]
    passcode: Annotated[StrictStr, Field(max_length=128, repr=False)]
    displayName: Annotated[StrictStr, Field(min_length=1, max_length=64)]
    expiresAt: AwareDatetime
    actorRole: Literal["HOST"]
    zak: Annotated[StrictStr, Field(min_length=1, max_length=8192, repr=False)]


class ZoomParticipantJoin(ConsultationModel):
    mode: Literal["EMBEDDED"]
    meetingNumber: MeetingNumber
    signature: Annotated[StrictStr, Field(min_length=1, max_length=4096, repr=False)]
    passcode: Annotated[StrictStr, Field(max_length=128, repr=False)]
    displayName: Annotated[StrictStr, Field(min_length=1, max_length=64)]
    expiresAt: AwareDatetime
    actorRole: Literal["PARTICIPANT"]


class ZoomLinkJoin(ConsultationModel):
    mode: Literal["LINK"]
    url: Annotated[
        StrictStr,
        Field(
            pattern=r"^https://(?:[A-Za-z0-9-]+\.)?zoom\.us/j/[0-9]{9,11}$",
            repr=False,
        ),
    ]


ZoomJoinConfig: TypeAlias = ZoomHostJoin | ZoomParticipantJoin | ZoomLinkJoin


class ZoomHostAuthorizationStart(ConsultationModel):
    authorizationUrl: Annotated[
        StrictStr,
        Field(pattern=r"^https://zoom\.us/oauth/authorize\?", repr=False),
    ]
    expiresAt: AwareDatetime


__all__ = [
    "CompleteWrite",
    "ConfirmWrite",
    "ConfirmedDetail",
    "ConfirmedHistory",
    "ConfirmedSummary",
    "ConsultationCreate",
    "ConsultationDoctor",
    "ConsultationHistory",
    "ConsultationRead",
    "ConsultationStaff",
    "ConsultationSummary",
    "DoctorContent",
    "DoctorEdit",
    "DoctorWorkspace",
    "Draft",
    "DraftWrite",
    "EffectiveStatement",
    "Error",
    "JoinRequest",
    "MeetingReadiness",
    "Outcome",
    "OutcomeWrite",
    "PreparationWrite",
    "RevisionWrite",
    "SourceState",
    "ZoomHostAuthorizationStart",
    "ZoomHostJoin",
    "ZoomJoinConfig",
    "ZoomLinkJoin",
    "ZoomParticipantJoin",
]
