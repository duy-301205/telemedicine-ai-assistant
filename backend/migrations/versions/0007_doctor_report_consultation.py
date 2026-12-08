from alembic import op
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    PrimaryKeyConstraint,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

revision = "0007_doctor_report_consultation"
down_revision = "0006_report_audit"
branch_labels = None
depends_on = None

_PRE_006_ACTIONS = (
    "'LOGIN', 'LOGIN_RATE_LIMITED', 'REFRESH', 'LOGOUT', 'SESSION_REVOKED', "
    "'PASSWORD_CHANGED', 'PASSWORD_RESET', 'BOOTSTRAP', 'USER_CREATED', "
    "'USER_UPDATED', 'ROLE_CHANGED', 'USER_LOCKED', 'USER_UNLOCKED', "
    "'ACCESS_DENIED', 'CASE_CREATED', 'CASE_ACCESS_GRANTED', 'CASE_ACCESS_REVOKED', "
    "'XRAY_UPLOAD', 'XRAY_REPLACE', 'XRAY_CONTENT_READ', 'XRAY_ANALYZE', 'XRAY_RETRY', "
    "'REPORT_GENERATE', 'REPORT_REGENERATE', 'REPORT_EXPORT', 'REPORT_ACCESS_DENIED'"
)
_FEATURE_006_ACTIONS = (
    "'DOCTOR_REPORT_DRAFT_SAVED', 'DOCTOR_REPORT_CONFIRMED', 'DOCTOR_REPORT_EXPORTED', "
    "'CONSULTATION_CREATED', 'CONSULTATION_LINKED', 'CONSULTATION_STARTED', "
    "'CONSULTATION_JOIN_ALLOWED', 'CONSULTATION_JOIN_DENIED', "
    "'CONSULTATION_OUTCOME_SAVED', 'CONSULTATION_COMPLETED'"
)
_SCOPED_ACTIONS = (
    "'DOCTOR_REPORT_DRAFT_SAVED', 'DOCTOR_REPORT_CONFIRMED', 'DOCTOR_REPORT_EXPORTED', "
    "'CONSULTATION_CREATED', 'CONSULTATION_LINKED', 'CONSULTATION_STARTED', "
    "'CONSULTATION_JOIN_ALLOWED', 'CONSULTATION_JOIN_DENIED', "
    "'CONSULTATION_OUTCOME_SAVED', 'CONSULTATION_COMPLETED'"
)
_TABLES = (
    "doctor_report_drafts",
    "confirmed_report_versions",
    "confirmed_report_current",
    "consultations",
    "consultation_meetings",
    "consultation_outcomes",
    "consultation_feature_mutation_receipts",
)


def _set_audit_actions(actions: str) -> None:
    op.drop_constraint("ck_audit_action", "audit_logs", type_="check")
    op.create_check_constraint(
        "ck_audit_action", "audit_logs", f"action IN ({actions})"
    )


def upgrade() -> None:
    op.create_table(
        "doctor_report_drafts",
        Column("id", Uuid, primary_key=True),
        Column("case_id", Uuid, nullable=False),
        Column("ai_report_id", Uuid, nullable=False),
        Column(
            "owner_user_id",
            Uuid,
            ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        Column("revision", Integer, nullable=False),
        Column("schema_version", Integer, nullable=False),
        Column("working_content", JSONB(none_as_null=True), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
        Column("updated_at", DateTime(timezone=True), nullable=False),
        ForeignKeyConstraint(
            ["case_id", "ai_report_id"],
            ["report_versions.case_id", "report_versions.id"],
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
    )
    op.create_index(
        "ix_doctor_report_drafts_case_owner",
        "doctor_report_drafts",
        ["case_id", "owner_user_id", "ai_report_id"],
    )

    op.create_table(
        "confirmed_report_versions",
        Column("id", Uuid, primary_key=True),
        Column("case_id", Uuid, nullable=False),
        Column("version", Integer, nullable=False),
        Column("ai_report_id", Uuid, nullable=False),
        Column("draft_id", Uuid, nullable=False),
        Column("draft_revision", Integer, nullable=False),
        Column(
            "confirmed_by",
            Uuid,
            ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        Column("confirmed_at", DateTime(timezone=True), nullable=False),
        Column("schema_version", Integer, nullable=False),
        Column("content_snapshot", JSONB(none_as_null=True), nullable=False),
        ForeignKeyConstraint(
            ["case_id", "ai_report_id"],
            ["report_versions.case_id", "report_versions.id"],
            name="fk_confirmed_report_versions_case_ai_report",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["case_id", "ai_report_id", "draft_id", "confirmed_by"],
            [
                "doctor_report_drafts.case_id",
                "doctor_report_drafts.ai_report_id",
                "doctor_report_drafts.id",
                "doctor_report_drafts.owner_user_id",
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
    )
    op.create_index(
        "ix_confirmed_report_versions_case_history",
        "confirmed_report_versions",
        ["case_id", text("version DESC")],
    )
    op.create_table(
        "confirmed_report_current",
        Column("case_id", Uuid, primary_key=True),
        Column("confirmed_report_id", Uuid, nullable=False),
        ForeignKeyConstraint(
            ["case_id", "confirmed_report_id"],
            ["confirmed_report_versions.case_id", "confirmed_report_versions.id"],
            name="fk_confirmed_report_current_case_version",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["case_id"],
            ["medical_cases.id"],
            name="fk_confirmed_report_current_case",
            ondelete="RESTRICT",
        ),
    )

    op.create_table(
        "consultations",
        Column("id", Uuid, primary_key=True),
        Column("case_id", Uuid, nullable=False),
        Column("sequence", Integer, nullable=False),
        Column(
            "host_doctor_id",
            Uuid,
            ForeignKey("users.id", ondelete="RESTRICT"),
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
            ["confirmed_report_versions.case_id", "confirmed_report_versions.id"],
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
    )
    op.create_index(
        "uq_consultations_case_unfinished",
        "consultations",
        ["case_id"],
        unique=True,
        postgresql_where=text("state IN ('PREPARING', 'IN_PROGRESS')"),
    )
    op.create_index(
        "ix_consultations_case_history",
        "consultations",
        ["case_id", text("sequence DESC")],
    )

    op.create_table(
        "consultation_meetings",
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
            ["consultations.case_id", "consultations.id"],
            name="fk_consultation_meetings_case_consultation",
            ondelete="RESTRICT",
        ),
        CheckConstraint("provider = 'ZOOM'", name="ck_consultation_meetings_provider"),
        CheckConstraint(
            "meeting_key ~ '^[A-Za-z0-9_-]{1,64}$'", name="ck_consultation_meetings_key"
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
    )
    op.create_index(
        "ix_consultation_meetings_case",
        "consultation_meetings",
        ["case_id", "consultation_id"],
    )

    op.create_table(
        "consultation_outcomes",
        Column("case_id", Uuid, nullable=False),
        Column("consultation_id", Uuid, primary_key=True),
        Column("notes", Text),
        Column("result", Text),
        Column(
            "saved_by",
            Uuid,
            ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        Column("saved_at", DateTime(timezone=True), nullable=False),
        ForeignKeyConstraint(
            ["case_id", "consultation_id"],
            ["consultations.case_id", "consultations.id"],
            name="fk_consultation_outcomes_case_consultation",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "(notes IS NULL OR (btrim(notes) <> '' AND char_length(notes) <= 8000)) "
            "AND (result IS NULL OR (btrim(result) <> '' AND char_length(result) <= 8000))",
            name="ck_consultation_outcomes_content",
        ),
    )
    op.create_index(
        "ix_consultation_outcomes_case",
        "consultation_outcomes",
        ["case_id", "consultation_id"],
    )

    op.create_table(
        "consultation_feature_mutation_receipts",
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
            ["medical_cases.id"],
            name="fk_consultation_mutation_receipts_case",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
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
    )
    op.create_index(
        "ix_consultation_mutation_receipts_case_created",
        "consultation_feature_mutation_receipts",
        ["case_id", text("created_at DESC")],
    )

    op.execute("""
        CREATE FUNCTION reject_confirmed_report_version_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Confirmed report versions are immutable'
                USING ERRCODE = 'check_violation';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER confirmed_report_versions_immutable
        BEFORE UPDATE OR DELETE ON confirmed_report_versions
        FOR EACH ROW EXECUTE FUNCTION reject_confirmed_report_version_mutation()
    """)

    _set_audit_actions(f"{_PRE_006_ACTIONS}, {_FEATURE_006_ACTIONS}")
    op.create_check_constraint(
        "ck_audit_consultation_case_action",
        "audit_logs",
        f"action NOT IN ({_SCOPED_ACTIONS}) OR case_id IS NOT NULL",
    )


def downgrade() -> None:
    op.execute(
        "LOCK TABLE "
        + ", ".join([*_TABLES, "audit_logs"])
        + " IN ACCESS EXCLUSIVE MODE"
    )
    table_checks = " OR ".join(f"EXISTS (SELECT 1 FROM {table})" for table in _TABLES)
    op.execute(f"""
        DO $$
        BEGIN
            IF {table_checks}
                OR EXISTS (SELECT 1 FROM audit_logs WHERE action IN ({_FEATURE_006_ACTIONS}))
            THEN
                RAISE EXCEPTION 'Downgrade would discard consultation data';
            END IF;
        END;
        $$
    """)
    op.drop_constraint("ck_audit_consultation_case_action", "audit_logs", type_="check")
    _set_audit_actions(_PRE_006_ACTIONS)
    op.execute(
        "DROP TRIGGER confirmed_report_versions_immutable ON confirmed_report_versions"
    )
    op.drop_table("consultation_feature_mutation_receipts")
    op.drop_table("consultation_outcomes")
    op.drop_table("consultation_meetings")
    op.drop_table("consultations")
    op.drop_table("confirmed_report_current")
    op.drop_table("confirmed_report_versions")
    op.drop_table("doctor_report_drafts")
    op.execute("DROP FUNCTION reject_confirmed_report_version_mutation()")
