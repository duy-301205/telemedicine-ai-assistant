from alembic import op
from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004_xray_management"
down_revision = "0003_medical_record"
branch_labels = None
depends_on = None

_PREVIOUS_ACTIONS = (
    "'LOGIN', 'LOGIN_RATE_LIMITED', 'REFRESH', 'LOGOUT', 'SESSION_REVOKED', "
    "'PASSWORD_CHANGED', 'PASSWORD_RESET', 'BOOTSTRAP', 'USER_CREATED', "
    "'USER_UPDATED', 'ROLE_CHANGED', 'USER_LOCKED', 'USER_UNLOCKED', 'ACCESS_DENIED', "
    "'CASE_CREATED', 'CASE_ACCESS_GRANTED', 'CASE_ACCESS_REVOKED'"
)
_XRAY_ACTIONS = (
    "'XRAY_UPLOAD', 'XRAY_REPLACE', 'XRAY_CONTENT_READ', 'XRAY_ANALYZE', 'XRAY_RETRY'"
)
_AUDIT_COLUMNS = ("case_id", "xray_image_id", "previous_xray_image_id")


def upgrade() -> None:
    op.create_table(
        "xray_images",
        Column("id", Uuid, primary_key=True),
        Column(
            "case_id",
            Uuid,
            ForeignKey("medical_cases.id", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
        ),
        Column(
            "uploaded_by",
            Uuid,
            ForeignKey("users.id", ondelete="RESTRICT"),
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
    )
    op.create_table(
        "xray_analyses",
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
    op.create_index("ix_xray_images_uploaded_by", "xray_images", ["uploaded_by"])
    for name in _AUDIT_COLUMNS:
        op.add_column("audit_logs", Column(name, Uuid()))
    op.drop_constraint("ck_audit_action", "audit_logs", type_="check")
    op.create_check_constraint(
        "ck_audit_action",
        "audit_logs",
        f"action IN ({_PREVIOUS_ACTIONS}, {_XRAY_ACTIONS})",
    )


def downgrade() -> None:
    op.execute(
        "LOCK TABLE xray_images, xray_analyses, audit_logs IN ACCESS EXCLUSIVE MODE"
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM xray_images)
                OR EXISTS (SELECT 1 FROM xray_analyses)
                OR EXISTS (
                    SELECT FROM audit_logs WHERE action IN ({_XRAY_ACTIONS})
                    OR case_id IS NOT NULL OR xray_image_id IS NOT NULL
                    OR previous_xray_image_id IS NOT NULL
                )
            THEN
                RAISE EXCEPTION 'Downgrade would discard X-ray data';
            END IF;
        END $$;
        """
    )
    op.drop_constraint("ck_audit_action", "audit_logs", type_="check")
    op.create_check_constraint(
        "ck_audit_action", "audit_logs", f"action IN ({_PREVIOUS_ACTIONS})"
    )
    for name in reversed(_AUDIT_COLUMNS):
        op.drop_column("audit_logs", name)
    op.drop_table("xray_analyses")
    op.drop_table("xray_images")
