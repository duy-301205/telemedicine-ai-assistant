import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_medical_record"
down_revision = "0002_auth_user_management"
branch_labels = None
depends_on = None

_AUTH_ACTIONS = (
    "'LOGIN', 'LOGIN_RATE_LIMITED', 'REFRESH', 'LOGOUT', 'SESSION_REVOKED', "
    "'PASSWORD_CHANGED', 'PASSWORD_RESET', 'BOOTSTRAP', 'USER_CREATED', "
    "'USER_UPDATED', 'ROLE_CHANGED', 'USER_LOCKED', 'USER_UNLOCKED', 'ACCESS_DENIED'"
)
_CASE_ACTIONS = "'CASE_CREATED', 'CASE_ACCESS_GRANTED', 'CASE_ACCESS_REVOKED'"


def upgrade() -> None:
    op.create_table(
        "medical_cases",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("responsible_doctor_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["responsible_doctor_id"], ["users.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_medical_cases_cursor", "medical_cases", ["created_at", "id"], unique=False
    )
    op.create_index(
        "ix_medical_cases_responsible_cursor",
        "medical_cases",
        ["responsible_doctor_id", "created_at", "id"],
        unique=False,
    )
    op.create_table(
        "medical_case_members",
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("granted_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["case_id"], ["medical_cases.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["granted_by_user_id"], ["users.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("case_id", "user_id"),
    )
    op.create_index(
        "ix_medical_case_members_user_case",
        "medical_case_members",
        ["user_id", "case_id"],
        unique=False,
    )
    op.create_table(
        "medical_documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("original_filename", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("page_count", sa.SmallInteger(), nullable=False),
        sa.Column("content_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_medical_documents_sha256"
        ),
        sa.CheckConstraint(
            "char_length(original_filename) BETWEEN 1 AND 255",
            name="ck_medical_documents_filename_length",
        ),
        sa.CheckConstraint(
            "page_count BETWEEN 1 AND 2", name="ck_medical_documents_pages"
        ),
        sa.CheckConstraint(
            "size_bytes BETWEEN 1 AND 10485760", name="ck_medical_documents_size"
        ),
        sa.ForeignKeyConstraint(["case_id"], ["medical_cases.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("case_id"),
    )
    op.create_table(
        "medical_extractions",
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("groups", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(status = 'succeeded') = (groups IS NOT NULL) AND (groups IS NULL OR jsonb_typeof(groups) = 'object') AND (status = 'failed') = (error_code IS NOT NULL)",
            name="ck_medical_extractions_payload",
        ),
        sa.CheckConstraint("source = 'mock'", name="ck_medical_extractions_source"),
        sa.CheckConstraint(
            "status IN ('succeeded', 'no_fixture', 'failed')",
            name="ck_medical_extractions_status",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"], ["medical_documents.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("document_id"),
    )

    op.drop_constraint("ck_audit_action", "audit_logs", type_="check")
    op.create_check_constraint(
        "ck_audit_action", "audit_logs", f"action IN ({_AUTH_ACTIONS}, {_CASE_ACTIONS})"
    )


def downgrade() -> None:
    # Hold writes until the guards and DDL complete in the same transaction.
    op.execute(
        "LOCK TABLE medical_cases, medical_case_members, medical_documents, "
        "medical_extractions, audit_logs IN ACCESS EXCLUSIVE MODE"
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM audit_logs WHERE action IN ({_CASE_ACTIONS})) THEN
                RAISE EXCEPTION 'Feature 003 audit evidence prevents downgrade';
            END IF;
            IF EXISTS (SELECT 1 FROM medical_cases) THEN
                RAISE EXCEPTION 'Feature 003 case data prevents downgrade';
            END IF;
        END
        $$;
        """
    )
    op.drop_table("medical_extractions")
    op.drop_table("medical_documents")
    op.drop_table("medical_case_members")
    op.drop_table("medical_cases")
    op.drop_constraint("ck_audit_action", "audit_logs", type_="check")
    op.create_check_constraint(
        "ck_audit_action", "audit_logs", f"action IN ({_AUTH_ACTIONS})"
    )
