from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Table,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase

from app.db.auth_models import User
from app.db.medical_record_models import MedicalCase


class XrayBase(DeclarativeBase):
    """X-ray tables referencing existing case and account identities."""


class XrayImage(XrayBase):
    __table__ = Table(
        "xray_images",
        XrayBase.metadata,
        Column("id", Uuid, primary_key=True),
        Column(
            "case_id",
            Uuid,
            ForeignKey(MedicalCase.__table__.c.id, ondelete="RESTRICT"),
            nullable=False,
            unique=True,
        ),
        Column(
            "uploaded_by",
            Uuid,
            ForeignKey(User.__table__.c.id, ondelete="RESTRICT"),
            nullable=False,
        ),
        Column("uploaded_at", DateTime(timezone=True), nullable=False),
        Column("pa_confirmed", Boolean, nullable=False),
        Column("source_media_type", Text, nullable=False),
        Column("source_size_bytes", Integer, nullable=False),
        Column("stored_size_bytes", Integer, nullable=False),
        Column("source_sha256", CHAR(64), nullable=False),
        Column("stored_sha256", CHAR(64), nullable=False),
        Column("source_orientation", SmallInteger, nullable=False),
        Column("width", Integer, nullable=False),
        Column("height", Integer, nullable=False),
        CheckConstraint("pa_confirmed", name="ck_xray_images_pa"),
        CheckConstraint(
            "source_media_type IN ('image/png', 'image/jpeg')",
            name="ck_xray_images_source_type",
        ),
        CheckConstraint(
            "source_size_bytes BETWEEN 1 AND 10485760 AND stored_size_bytes BETWEEN 1 AND 83886080",
            name="ck_xray_images_sizes",
        ),
        CheckConstraint(
            "source_sha256 ~ '^[0-9a-f]{64}$' AND stored_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_xray_images_hashes",
        ),
        CheckConstraint(
            "source_orientation BETWEEN 1 AND 8", name="ck_xray_images_orientation"
        ),
        CheckConstraint(
            "width BETWEEN 1 AND 8192 AND height BETWEEN 1 AND 8192 AND CAST(width AS bigint) * height <= 16777216",
            name="ck_xray_images_dimensions",
        ),
        Index("ix_xray_images_uploaded_by", "uploaded_by"),
    )


class XrayAnalysis(XrayBase):
    __table__ = Table(
        "xray_analyses",
        XrayBase.metadata,
        Column(
            "image_id",
            Uuid,
            ForeignKey("xray_images.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        Column("status", Text, nullable=False),
        Column("attempt_id", Uuid, nullable=False),
        Column("started_at", DateTime(timezone=True), nullable=False),
        Column("finished_at", DateTime(timezone=True)),
        Column("provider_id", Text, nullable=False),
        Column("provider_version", Text, nullable=False),
        Column("predictions", JSONB(none_as_null=True)),
        Column("error_code", Text),
        Column("retryable", Boolean),
        CheckConstraint(
            "status IN ('in_progress', 'succeeded', 'no_fixture', 'failed')",
            name="ck_xray_analyses_status",
        ),
        CheckConstraint(
            "btrim(provider_id) <> '' AND btrim(provider_version) <> ''",
            name="ck_xray_analyses_provider",
        ),
        CheckConstraint(
            "(status = 'in_progress') = (finished_at IS NULL)",
            name="ck_xray_analyses_finished",
        ),
        CheckConstraint(
            "(status = 'succeeded') = (predictions IS NOT NULL) "
            "AND (predictions IS NULL OR jsonb_typeof(predictions) = 'array') "
            "AND (status = 'failed') = (error_code IS NOT NULL) "
            "AND (status = 'failed') = (retryable IS NOT NULL)",
            name="ck_xray_analyses_payload",
        ),
    )
