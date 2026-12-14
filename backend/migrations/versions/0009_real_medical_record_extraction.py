"""Extend medical_extractions for real Gemini extraction provenance and attempts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0009_real_medical_extraction"
down_revision = "0008_medical_case_number"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("medical_extractions", sa.Column("pipeline_key", sa.Text()))
    op.add_column(
        "medical_extractions",
        sa.Column("metadata_json", JSONB(none_as_null=True)),
    )
    op.add_column(
        "medical_extractions",
        sa.Column("last_attempt", JSONB(none_as_null=True)),
    )

    op.drop_constraint(
        "ck_medical_extractions_source", "medical_extractions", type_="check"
    )
    op.create_check_constraint(
        "ck_medical_extractions_source",
        "medical_extractions",
        "source IN ('mock', 'gemini')",
    )
    op.create_check_constraint(
        "ck_medical_extractions_no_fixture_mock_only",
        "medical_extractions",
        "NOT (source = 'gemini' AND status = 'no_fixture')",
    )
    op.create_check_constraint(
        "ck_medical_extractions_real_pipeline_key",
        "medical_extractions",
        "source = 'mock' OR pipeline_key IS NOT NULL",
    )
    op.create_check_constraint(
        "ck_medical_extractions_metadata_type",
        "medical_extractions",
        "metadata_json IS NULL OR jsonb_typeof(metadata_json) = 'object'",
    )
    op.create_check_constraint(
        "ck_medical_extractions_real_metadata",
        "medical_extractions",
        "NOT (source = 'gemini' AND status = 'succeeded') OR metadata_json IS NOT NULL",
    )
    op.create_check_constraint(
        "ck_medical_extractions_last_attempt_type",
        "medical_extractions",
        "last_attempt IS NULL OR jsonb_typeof(last_attempt) = 'object'",
    )


def downgrade() -> None:
    op.execute("LOCK TABLE medical_extractions IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM medical_extractions
                WHERE source <> 'mock'
                   OR pipeline_key IS NOT NULL
                   OR metadata_json IS NOT NULL
                   OR last_attempt IS NOT NULL
            ) THEN
                RAISE EXCEPTION 'Downgrade would discard real extraction data';
            END IF;
        END;
        $$
    """)

    op.drop_constraint(
        "ck_medical_extractions_last_attempt_type",
        "medical_extractions",
        type_="check",
    )
    op.drop_constraint(
        "ck_medical_extractions_real_metadata", "medical_extractions", type_="check"
    )
    op.drop_constraint(
        "ck_medical_extractions_metadata_type", "medical_extractions", type_="check"
    )
    op.drop_constraint(
        "ck_medical_extractions_real_pipeline_key",
        "medical_extractions",
        type_="check",
    )
    op.drop_constraint(
        "ck_medical_extractions_no_fixture_mock_only",
        "medical_extractions",
        type_="check",
    )
    op.drop_constraint(
        "ck_medical_extractions_source", "medical_extractions", type_="check"
    )
    op.create_check_constraint(
        "ck_medical_extractions_source",
        "medical_extractions",
        "source = 'mock'",
    )

    op.drop_column("medical_extractions", "last_attempt")
    op.drop_column("medical_extractions", "metadata_json")
    op.drop_column("medical_extractions", "pipeline_key")
