from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase

from app.db.auth_models import User
from app.db.medical_record_models import MedicalCase


class ReportBase(DeclarativeBase):
    """Report persistence metadata."""


class ReportVersion(ReportBase):
    __table__ = Table(
        "report_versions",
        ReportBase.metadata,
        Column("id", Uuid, primary_key=True),
        Column(
            "case_id",
            Uuid,
            ForeignKey(MedicalCase.__table__.c.id, ondelete="RESTRICT"),
            nullable=False,
        ),
        Column("version", Integer, nullable=False),
        Column("generator_id", Text, nullable=False),
        Column("generator_version", Text, nullable=False),
        Column("source_fingerprint", Text, nullable=False),
        Column("schema_version", Integer, nullable=False),
        Column("source_snapshot", JSONB(none_as_null=True), nullable=False),
        Column("content", JSONB(none_as_null=True), nullable=False),
        Column(
            "created_by",
            Uuid,
            ForeignKey(User.__table__.c.id, ondelete="RESTRICT"),
            nullable=False,
        ),
        Column("created_at", DateTime(timezone=True), nullable=False),
        UniqueConstraint("case_id", "id", name="uq_report_versions_case_id_id"),
        UniqueConstraint("case_id", "version", name="uq_report_versions_case_version"),
        UniqueConstraint(
            "case_id",
            "source_fingerprint",
            "generator_id",
            "generator_version",
            name="uq_report_versions_source_generator",
        ),
        CheckConstraint(
            "version > 0 AND schema_version > 0", name="ck_report_versions_version"
        ),
        CheckConstraint(
            "btrim(generator_id) <> '' AND btrim(generator_version) <> ''",
            name="ck_report_versions_generator",
        ),
        CheckConstraint(
            "source_fingerprint ~ '^[0-9a-f]{64}$'",
            name="ck_report_versions_fingerprint",
        ),
        CheckConstraint(
            "jsonb_typeof(source_snapshot) = 'object' AND jsonb_typeof(content) = 'object'",
            name="ck_report_versions_payloads",
        ),
    )


class ReportCurrent(ReportBase):
    __table__ = Table(
        "report_current",
        ReportBase.metadata,
        Column(
            "case_id",
            Uuid,
            ForeignKey(MedicalCase.__table__.c.id, ondelete="RESTRICT"),
            primary_key=True,
        ),
        Column("report_id", Uuid, nullable=False),
        ForeignKeyConstraint(
            ["case_id", "report_id"],
            [ReportVersion.__table__.c.case_id, ReportVersion.__table__.c.id],
            name="fk_report_current_case_version",
            ondelete="RESTRICT",
        ),
    )
