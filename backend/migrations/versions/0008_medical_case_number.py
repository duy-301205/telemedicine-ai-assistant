"""Assign stable display numbers to medical cases."""

import sqlalchemy as sa
from alembic import op

revision = "0008_medical_case_number"
down_revision = "0007_doctor_report_consultation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("medical_cases", sa.Column("case_number", sa.BigInteger()))
    op.execute("""
        WITH numbered AS (
            SELECT id, row_number() OVER (ORDER BY created_at, id) AS case_number
            FROM medical_cases
        )
        UPDATE medical_cases AS cases
        SET case_number = numbered.case_number
        FROM numbered
        WHERE cases.id = numbered.id
    """)
    op.alter_column("medical_cases", "case_number", nullable=False)
    op.execute("""
        ALTER TABLE medical_cases
        ALTER COLUMN case_number ADD GENERATED ALWAYS AS IDENTITY
    """)
    op.execute("""
        SELECT setval(
            pg_get_serial_sequence('medical_cases', 'case_number'),
            COALESCE(max(case_number), 1),
            count(*) > 0
        )
        FROM medical_cases
    """)
    op.create_unique_constraint(
        "uq_medical_cases_case_number", "medical_cases", ["case_number"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_medical_cases_case_number", "medical_cases", type_="unique")
    op.drop_column("medical_cases", "case_number")
