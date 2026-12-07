"""Database model registration points grouped by bounded context."""

from app.db.consultation_models import (
    ConfirmedReportCurrent,
    ConfirmedReportVersion,
    Consultation,
    ConsultationBase,
    ConsultationFeatureMutationReceipt,
    ConsultationMeeting,
    ConsultationOutcome,
    DoctorReportDraft,
)

__all__ = [
    "Consultation",
    "ConsultationBase",
    "ConsultationFeatureMutationReceipt",
    "ConsultationMeeting",
    "ConsultationOutcome",
    "ConfirmedReportCurrent",
    "ConfirmedReportVersion",
    "DoctorReportDraft",
]
