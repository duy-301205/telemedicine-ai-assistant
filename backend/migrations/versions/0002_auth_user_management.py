"""Create Authentication and User Management tables."""

import sqlalchemy as sa
from alembic import op

revision = "0002_auth_user_management"
down_revision = "0001_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "admin_guard",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.CheckConstraint("id = 1", name="ck_admin_guard_id"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "login_rate_state",
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("key_digest", sa.LargeBinary(), nullable=False),
        sa.Column("blocked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cleanup_after", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("scope IN ('SOURCE', 'PAIR')", name="ck_login_rate_scope"),
        sa.CheckConstraint(
            "octet_length(key_digest) = 32", name="ck_login_rate_digest_length"
        ),
        sa.PrimaryKeyConstraint("scope", "key_digest"),
    )
    op.create_index(
        "ix_login_rate_cleanup", "login_rate_state", ["cleanup_after"], unique=False
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("must_change_password", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "email <> '' AND email = lower(btrim(email))", name="ck_users_email"
        ),
        sa.CheckConstraint(
            "role IN ('ADMIN', 'DOCTOR', 'STAFF')", name="ck_users_role"
        ),
        sa.CheckConstraint("status IN ('ACTIVE', 'LOCKED')", name="ck_users_status"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )
    op.create_index(
        "ix_users_active_admin",
        "users",
        ["id"],
        unique=False,
        postgresql_where=sa.text("role = 'ADMIN' AND status = 'ACTIVE'"),
    )
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("target_user_id", sa.Uuid(), nullable=True),
        sa.Column("actor_kind", sa.Text(), nullable=False),
        sa.Column("operator_ref", sa.String(length=192), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("reason_code", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "action IN ('LOGIN', 'LOGIN_RATE_LIMITED', 'REFRESH', 'LOGOUT', 'SESSION_REVOKED', 'PASSWORD_CHANGED', 'PASSWORD_RESET', 'BOOTSTRAP', 'USER_CREATED', 'USER_UPDATED', 'ROLE_CHANGED', 'USER_LOCKED', 'USER_UNLOCKED', 'ACCESS_DENIED')",
            name="ck_audit_action",
        ),
        sa.CheckConstraint(
            "actor_kind = 'USER' OR actor_user_id IS NULL", name="ck_audit_actor_user"
        ),
        sa.CheckConstraint(
            "actor_kind IN ('USER', 'OPERATOR', 'SYSTEM')", name="ck_audit_actor_kind"
        ),
        sa.CheckConstraint(
            "operator_ref IS NULL OR (actor_kind = 'OPERATOR' AND actor_user_id IS NULL AND operator_ref ~ '^(windows-sid:S-[0-9]+(-[0-9]+)+|posix-euid:[0-9]+)$')",
            name="ck_audit_operator_ref",
        ),
        sa.CheckConstraint(
            "outcome IN ('SUCCESS', 'FAILURE', 'DENIED')", name="ck_audit_outcome"
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["target_user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_audit_logs_time",
        "audit_logs",
        [sa.literal_column("occurred_at DESC"), sa.literal_column("id DESC")],
        unique=False,
    )
    op.create_table(
        "authentication_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("absolute_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revocation_reason", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "(revoked_at IS NULL) = (revocation_reason IS NULL)",
            name="ck_auth_sessions_revocation",
        ),
        sa.CheckConstraint(
            "created_at <= last_activity_at AND last_activity_at < absolute_expires_at AND (revoked_at IS NULL OR revoked_at >= created_at)",
            name="ck_auth_sessions_times",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_auth_sessions_expiry",
        "authentication_sessions",
        ["absolute_expires_at", "id"],
        unique=False,
    )
    op.create_index(
        "ix_auth_sessions_unrevoked_user",
        "authentication_sessions",
        ["user_id"],
        unique=False,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_table(
        "login_rate_events",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("key_digest", sa.LargeBinary(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["scope", "key_digest"],
            ["login_rate_state.scope", "login_rate_state.key_digest"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_login_rate_events_window",
        "login_rate_events",
        ["scope", "key_digest", "occurred_at"],
        unique=False,
    )
    op.create_table(
        "refresh_tokens",
        sa.Column("token_digest", sa.LargeBinary(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("consumed_at >= issued_at", name="ck_refresh_consumed_time"),
        sa.CheckConstraint(
            "octet_length(token_digest) = 32", name="ck_refresh_digest_length"
        ),
        sa.ForeignKeyConstraint(
            ["session_id"], ["authentication_sessions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("token_digest"),
    )
    op.create_index(
        "ix_refresh_session", "refresh_tokens", ["session_id"], unique=False
    )
    op.create_index(
        "uq_refresh_current_session",
        "refresh_tokens",
        ["session_id"],
        unique=True,
        postgresql_where=sa.text("consumed_at IS NULL"),
    )
    op.execute("INSERT INTO admin_guard (id) VALUES (1)")


def downgrade() -> None:
    op.drop_table("refresh_tokens")
    op.drop_table("login_rate_events")
    op.drop_table("authentication_sessions")
    op.drop_table("audit_logs")
    op.drop_table("users")
    op.drop_table("login_rate_state")
    op.drop_table("admin_guard")
