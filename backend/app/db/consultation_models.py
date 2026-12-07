from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    PrimaryKeyConstraint,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase

from app.db.auth_models import User
from app.db.medical_record_models import MedicalCase
from app.db.report_models import ReportVersion


class ConsultationBase(DeclarativeBase):
    """Feature 006 persistence metadata; migrations remain explicitly versioned."""


class DoctorReportDraft(ConsultationBase):
    __table__ = Table(
        "doctor_report_drafts",
        ConsultationBase.metadata,
        Column("id", Uuid, primary_key=True),
        Column("case_id", Uuid, nullable=False),
        Column("ai_report_id", Uuid, nullable=False),
        Column(
            "owner_user_id",
            Uuid,
            ForeignKey(User.__table__.c.id, ondelete="RESTRICT"),
            nullable=False,
        ),
        Column("revision", Integer, nullable=False),
        Column("schema_version", Integer, nullable=False),
        Column("working_content", JSONB(none_as_null=True), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
        Column("updated_at", DateTime(timezone=True), nullable=False),
        ForeignKeyConstraint(
            ["case_id", "ai_report_id"],
            [ReportVersion.__table__.c.case_id, ReportVersion.__table__.c.id],
            name="fk_doctor_report_drafts_case_ai_report",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "case_id",
            "ai_report_id",
            "owner_user_id",
            name="uq_doctor_report_drafts_case_ai_owner",
        ),
        UniqueConstraint(
            "case_id",
            "ai_report_id",
            "id",
            "owner_user_id",
            name="uq_doctor_report_drafts_confirmed_identity",
        ),
        CheckConstraint("revision > 0", name="ck_doctor_report_drafts_revision"),
        CheckConstraint(
            "schema_version > 0", name="ck_doctor_report_drafts_schema_version"
        ),
        CheckConstraint(
            "jsonb_typeof(working_content) = 'object'",
            name="ck_doctor_report_drafts_content",
        ),
        CheckConstraint(
            "created_at <= updated_at", name="ck_doctor_report_drafts_times"
        ),
        Index(
            "ix_doctor_report_drafts_case_owner",
            "case_id",
            "owner_user_id",
            "ai_report_id",
        ),
    )


class ConfirmedReportVersion(ConsultationBase):
    __table__ = Table(
        "confirmed_report_versions",
        ConsultationBase.metadata,
        Column("id", Uuid, primary_key=True),
        Column("case_id", Uuid, nullable=False),
        Column("version", Integer, nullable=False),
        Column("ai_report_id", Uuid, nullable=False),
        Column("draft_id", Uuid, nullable=False),
        Column("draft_revision", Integer, nullable=False),
        Column(
            "confirmed_by",
            Uuid,
            ForeignKey(User.__table__.c.id, ondelete="RESTRICT"),
            nullable=False,
        ),
        Column("confirmed_at", DateTime(timezone=True), nullable=False),
        Column("schema_version", Integer, nullable=False),
        Column("content_snapshot", JSONB(none_as_null=True), nullable=False),
        ForeignKeyConstraint(
            ["case_id", "ai_report_id"],
            [ReportVersion.__table__.c.case_id, ReportVersion.__table__.c.id],
            name="fk_confirmed_report_versions_case_ai_report",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["case_id", "ai_report_id", "draft_id", "confirmed_by"],
            [
                DoctorReportDraft.__table__.c.case_id,
                DoctorReportDraft.__table__.c.ai_report_id,
                DoctorReportDraft.__table__.c.id,
                DoctorReportDraft.__table__.c.owner_user_id,
            ],
            name="fk_confirmed_report_versions_owned_draft_revision",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "case_id", "id", name="uq_confirmed_report_versions_case_id_id"
        ),
        UniqueConstraint(
            "case_id", "version", name="uq_confirmed_report_versions_case_version"
        ),
        UniqueConstraint(
            "draft_id",
            "draft_revision",
            name="uq_confirmed_report_versions_draft_revision",
        ),
        CheckConstraint("version > 0", name="ck_confirmed_report_versions_version"),
        CheckConstraint(
            "draft_revision > 0", name="ck_confirmed_report_versions_draft_revision"
        ),
        CheckConstraint(
            "schema_version > 0", name="ck_confirmed_report_versions_schema_version"
        ),
        CheckConstraint(
            "jsonb_typeof(content_snapshot) = 'object'",
            name="ck_confirmed_report_versions_content",
        ),
        Index(
            "ix_confirmed_report_versions_case_history", "case_id", text("version DESC")
        ),
    )


class ConfirmedReportCurrent(ConsultationBase):
    __table__ = Table(
        "confirmed_report_current",
        ConsultationBase.metadata,
        Column("case_id", Uuid, primary_key=True),
        Column("confirmed_report_id", Uuid, nullable=False),
        ForeignKeyConstraint(
            ["case_id", "confirmed_report_id"],
            [
                ConfirmedReportVersion.__table__.c.case_id,
                ConfirmedReportVersion.__table__.c.id,
            ],
            name="fk_confirmed_report_current_case_version",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["case_id"],
            [MedicalCase.__table__.c.id],
            name="fk_confirmed_report_current_case",
            ondelete="RESTRICT",
        ),
    )


class Consultation(ConsultationBase):
    __table__ = Table(
        "consultations",
        ConsultationBase.metadata,
        Column("id", Uuid, primary_key=True),
        Column("case_id", Uuid, nullable=False),
        Column("sequence", Integer, nullable=False),
        Column(
            "host_doctor_id",
            Uuid,
            ForeignKey(User.__table__.c.id, ondelete="RESTRICT"),
            nullable=False,
        ),
        Column("confirmed_report_id", Uuid, nullable=False),
        Column("revision", Integer, nullable=False),
        Column("state", Text, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
        Column("started_at", DateTime(timezone=True)),
        Column("completed_at", DateTime(timezone=True)),
        ForeignKeyConstraint(
            ["case_id", "confirmed_report_id"],
            [
                ConfirmedReportVersion.__table__.c.case_id,
                ConfirmedReportVersion.__table__.c.id,
            ],
            name="fk_consultations_case_confirmed_report",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("case_id", "id", name="uq_consultations_case_id_id"),
        UniqueConstraint("case_id", "sequence", name="uq_consultations_case_sequence"),
        CheckConstraint("sequence > 0", name="ck_consultations_sequence"),
        CheckConstraint("revision > 0", name="ck_consultations_revision"),
        CheckConstraint(
            "state IN ('PREPARING', 'IN_PROGRESS', 'COMPLETED')",
            name="ck_consultations_state",
        ),
        CheckConstraint(
            "(state = 'PREPARING' AND started_at IS NULL AND completed_at IS NULL) OR "
            "(state = 'IN_PROGRESS' AND started_at IS NOT NULL AND completed_at IS NULL) OR "
            "(state = 'COMPLETED' AND started_at IS NOT NULL AND completed_at IS NOT NULL)",
            name="ck_consultations_lifecycle_times",
        ),
        CheckConstraint(
            "(started_at IS NULL OR created_at <= started_at) AND "
            "(completed_at IS NULL OR started_at <= completed_at)",
            name="ck_consultations_timestamp_order",
        ),
        Index(
            "uq_consultations_case_unfinished",
            "case_id",
            unique=True,
            postgresql_where=text("state IN ('PREPARING', 'IN_PROGRESS')"),
        ),
        Index("ix_consultations_case_history", "case_id", text("sequence DESC")),
    )


class ConsultationMeeting(ConsultationBase):
    __table__ = Table(
        "consultation_meetings",
        ConsultationBase.metadata,
        Column("case_id", Uuid, nullable=False),
        Column("consultation_id", Uuid, primary_key=True),
        Column("provider", Text, nullable=False),
        Column("meeting_key", Text, nullable=False),
        Column("provider_meeting_number", Text, nullable=False),
        Column("provider_account_id", Text, nullable=False),
        Column("provider_host_user_id", Text, nullable=False),
        Column("binding_revision", Integer, nullable=False),
        Column("observation", Text, nullable=False),
        Column("observed_at", DateTime(timezone=True)),
        ForeignKeyConstraint(
            ["case_id", "consultation_id"],
            [Consultation.__table__.c.case_id, Consultation.__table__.c.id],
            name="fk_consultation_meetings_case_consultation",
            ondelete="RESTRICT",
        ),
        CheckConstraint("provider = 'ZOOM'", name="ck_consultation_meetings_provider"),
        CheckConstraint(
            "meeting_key ~ '^[A-Za-z0-9_-]{1,64}$'",
            name="ck_consultation_meetings_key",
        ),
        CheckConstraint(
            "provider_meeting_number ~ '^[0-9]{9,11}$'",
            name="ck_consultation_meetings_number",
        ),
        CheckConstraint(
            "btrim(provider_account_id) <> '' AND btrim(provider_host_user_id) <> ''",
            name="ck_consultation_meetings_binding_ids",
        ),
        CheckConstraint(
            "binding_revision > 0", name="ck_consultation_meetings_binding_revision"
        ),
        CheckConstraint(
            "observation IN ('UNKNOWN', 'WAITING', 'RUNNING', 'ENDED')",
            name="ck_consultation_meetings_observation",
        ),
        Index("ix_consultation_meetings_case", "case_id", "consultation_id"),
    )


class ConsultationOutcome(ConsultationBase):
    __table__ = Table(
        "consultation_outcomes",
        ConsultationBase.metadata,
        Column("case_id", Uuid, nullable=False),
        Column("consultation_id", Uuid, primary_key=True),
        Column("notes", Text),
        Column("result", Text),
        Column(
            "saved_by",
            Uuid,
            ForeignKey(User.__table__.c.id, ondelete="RESTRICT"),
            nullable=False,
        ),
        Column("saved_at", DateTime(timezone=True), nullable=False),
        ForeignKeyConstraint(
            ["case_id", "consultation_id"],
            [Consultation.__table__.c.case_id, Consultation.__table__.c.id],
            name="fk_consultation_outcomes_case_consultation",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "(notes IS NULL OR (btrim(notes) <> '' AND char_length(notes) <= 8000)) "
            "AND (result IS NULL OR (btrim(result) <> '' AND char_length(result) <= 8000))",
            name="ck_consultation_outcomes_content",
        ),
        Index("ix_consultation_outcomes_case", "case_id", "consultation_id"),
    )


class ConsultationFeatureMutationReceipt(ConsultationBase):
    __table__ = Table(
        "consultation_feature_mutation_receipts",
        ConsultationBase.metadata,
        Column("actor_user_id", Uuid, nullable=False),
        Column("case_id", Uuid, nullable=False),
        Column("operation", Text, nullable=False),
        Column("target_key", Text, nullable=False),
        Column("idempotency_key", Text, nullable=False),
        Column("request_digest", Text, nullable=False),
        Column("resource_id", Uuid, nullable=False),
        Column("committed_revision", Integer, nullable=False),
        Column("status_code", Integer, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
        ForeignKeyConstraint(
            ["case_id"],
            [MedicalCase.__table__.c.id],
            name="fk_consultation_mutation_receipts_case",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["actor_user_id"],
            [User.__table__.c.id],
            name="fk_consultation_mutation_receipts_actor",
            ondelete="RESTRICT",
        ),
        PrimaryKeyConstraint(
            "actor_user_id",
            "case_id",
            "operation",
            "target_key",
            "idempotency_key",
            name="pk_consultation_feature_mutation_receipts",
        ),
        CheckConstraint(
            "operation IN ('SAVE_DRAFT', 'CONFIRM_REPORT', 'EXPORT_REPORT', "
            "'CREATE_CONSULTATION', 'UPDATE_PREPARATION', 'START_CONSULTATION', "
            "'SAVE_OUTCOME', 'COMPLETE_CONSULTATION')",
            name="ck_consultation_mutation_receipts_operation",
        ),
        CheckConstraint(
            "btrim(target_key) <> '' AND btrim(idempotency_key) <> ''",
            name="ck_consultation_mutation_receipts_key",
        ),
        CheckConstraint(
            "request_digest ~ '^[0-9a-f]{64}$'",
            name="ck_consultation_mutation_receipts_digest",
        ),
        CheckConstraint(
            "committed_revision > 0", name="ck_consultation_mutation_receipts_revision"
        ),
        CheckConstraint(
            "status_code BETWEEN 200 AND 299",
            name="ck_consultation_mutation_receipts_status",
        ),
        Index(
            "ix_consultation_mutation_receipts_case_created",
            "case_id",
            text("created_at DESC"),
        ),
    )
