from alembic import op
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005_report_generation"
down_revision = "0004_xray_management"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "report_versions",
        Column("id", Uuid, primary_key=True),
        Column(
            "case_id",
            Uuid,
            ForeignKey("medical_cases.id", ondelete="RESTRICT"),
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
            ForeignKey("users.id", ondelete="RESTRICT"),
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
    op.create_table(
        "report_current",
        Column(
            "case_id",
            Uuid,
            ForeignKey("medical_cases.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        Column("report_id", Uuid, nullable=False),
        ForeignKeyConstraint(
            ["case_id", "report_id"],
            ["report_versions.case_id", "report_versions.id"],
            name="fk_report_current_case_version",
            ondelete="RESTRICT",
        ),
    )
    op.execute("""
        CREATE FUNCTION reject_report_version_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Published report versions are immutable'
                USING ERRCODE = 'check_violation';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER report_versions_immutable
        BEFORE UPDATE OR DELETE ON report_versions
        FOR EACH ROW EXECUTE FUNCTION reject_report_version_mutation()
    """)


def downgrade() -> None:
    op.execute("LOCK TABLE report_current, report_versions IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM report_versions)
                OR EXISTS (SELECT 1 FROM report_current)
            THEN
                RAISE EXCEPTION 'Downgrade would discard report data';
            END IF;
        END;
        $$
    """)
    op.drop_table("report_current")
    op.drop_table("report_versions")
    op.execute("DROP FUNCTION reject_report_version_mutation()")
