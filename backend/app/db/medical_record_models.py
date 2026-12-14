from sqlalchemy import (
    CHAR,
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    SmallInteger,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase

from app.db.auth_models import User


class MedicalRecordBase(DeclarativeBase):
    """Feature metadata, referencing the existing User table."""


class MedicalCase(MedicalRecordBase):
    __table__ = Table(
        "medical_cases",
        MedicalRecordBase.metadata,
        Column("id", Uuid, primary_key=True),
        Column("case_number", BigInteger, Identity(always=True), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
        Column(
            "created_by_user_id",
            Uuid,
            ForeignKey(User.__table__.c.id, ondelete="RESTRICT"),
            nullable=False,
        ),
        Column(
            "responsible_doctor_id",
            Uuid,
            ForeignKey(User.__table__.c.id, ondelete="RESTRICT"),
            nullable=False,
        ),
        UniqueConstraint("case_number", name="uq_medical_cases_case_number"),
        Index("ix_medical_cases_cursor", "created_at", "id"),
        Index(
            "ix_medical_cases_responsible_cursor",
            "responsible_doctor_id",
            "created_at",
            "id",
        ),
    )


class MedicalCaseMember(MedicalRecordBase):
    __table__ = Table(
        "medical_case_members",
        MedicalRecordBase.metadata,
        Column(
            "case_id",
            Uuid,
            ForeignKey("medical_cases.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        Column(
            "user_id",
            Uuid,
            ForeignKey(User.__table__.c.id, ondelete="RESTRICT"),
            primary_key=True,
        ),
        Column(
            "granted_by_user_id",
            Uuid,
            ForeignKey(User.__table__.c.id, ondelete="RESTRICT"),
            nullable=False,
        ),
        Column("granted_at", DateTime(timezone=True), nullable=False),
        Index("ix_medical_case_members_user_case", "user_id", "case_id"),
    )


class MedicalDocument(MedicalRecordBase):
    __table__ = Table(
        "medical_documents",
        MedicalRecordBase.metadata,
        Column("id", Uuid, primary_key=True),
        Column(
            "case_id",
            Uuid,
            ForeignKey("medical_cases.id", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
        ),
        Column("original_filename", Text, nullable=False),
        Column("size_bytes", Integer, nullable=False),
        Column("page_count", SmallInteger, nullable=False),
        Column("content_sha256", CHAR(64), nullable=False),
        Column("uploaded_at", DateTime(timezone=True), nullable=False),
        CheckConstraint(
            "char_length(original_filename) BETWEEN 1 AND 255",
            name="ck_medical_documents_filename_length",
        ),
        CheckConstraint(
            "size_bytes BETWEEN 1 AND 10485760", name="ck_medical_documents_size"
        ),
        CheckConstraint(
            "page_count BETWEEN 1 AND 2", name="ck_medical_documents_pages"
        ),
        CheckConstraint(
            "content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_medical_documents_sha256"
        ),
    )


class MedicalExtraction(MedicalRecordBase):
    __table__ = Table(
        "medical_extractions",
        MedicalRecordBase.metadata,
        Column(
            "document_id",
            Uuid,
            ForeignKey("medical_documents.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        Column("source", Text, nullable=False),
        Column("status", Text, nullable=False),
        Column("groups", JSONB(none_as_null=True)),
        Column("error_code", Text),
        Column("updated_at", DateTime(timezone=True), nullable=False),
        Column("pipeline_key", Text),
        Column("metadata_json", JSONB(none_as_null=True)),
        Column("last_attempt", JSONB(none_as_null=True)),
        CheckConstraint(
            "source IN ('mock', 'gemini')", name="ck_medical_extractions_source"
        ),
        CheckConstraint(
            "status IN ('succeeded', 'no_fixture', 'failed')",
            name="ck_medical_extractions_status",
        ),
        CheckConstraint(
            "NOT (source = 'gemini' AND status = 'no_fixture')",
            name="ck_medical_extractions_no_fixture_mock_only",
        ),
        CheckConstraint(
            "(status = 'succeeded') = (groups IS NOT NULL) "
            "AND (groups IS NULL OR jsonb_typeof(groups) = 'object') "
            "AND (status = 'failed') = (error_code IS NOT NULL)",
            name="ck_medical_extractions_payload",
        ),
        CheckConstraint(
            "source = 'mock' OR pipeline_key IS NOT NULL",
            name="ck_medical_extractions_real_pipeline_key",
        ),
        CheckConstraint(
            "metadata_json IS NULL OR jsonb_typeof(metadata_json) = 'object'",
            name="ck_medical_extractions_metadata_type",
        ),
        CheckConstraint(
            "NOT (source = 'gemini' AND status = 'succeeded') OR metadata_json IS NOT NULL",
            name="ck_medical_extractions_real_metadata",
        ),
        CheckConstraint(
            "last_attempt IS NULL OR jsonb_typeof(last_attempt) = 'object'",
            name="ck_medical_extractions_last_attempt_type",
        ),
    )
