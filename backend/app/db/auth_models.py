from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    Table,
    Text,
    Uuid,
    text,
)
from sqlalchemy.orm import DeclarativeBase


class AuthBase(DeclarativeBase):
    pass


class User(AuthBase):
    __table__ = Table(
        "users",
        AuthBase.metadata,
        Column("id", Uuid, primary_key=True),
        Column("email", Text, nullable=False, unique=True),
        Column("display_name", Text, nullable=False),
        Column("password_hash", Text, nullable=False),
        Column("role", Text, nullable=False),
        Column("status", Text, nullable=False),
        Column("must_change_password", Boolean, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
        Column("updated_at", DateTime(timezone=True), nullable=False),
        CheckConstraint(
            "email <> '' AND email = lower(btrim(email))", name="ck_users_email"
        ),
        CheckConstraint("role IN ('ADMIN', 'DOCTOR', 'STAFF')", name="ck_users_role"),
        CheckConstraint("status IN ('ACTIVE', 'LOCKED')", name="ck_users_status"),
        Index(
            "ix_users_active_admin",
            "id",
            postgresql_where=text("role = 'ADMIN' AND status = 'ACTIVE'"),
        ),
    )


class AuthenticationSession(AuthBase):
    __table__ = Table(
        "authentication_sessions",
        AuthBase.metadata,
        Column("id", Uuid, primary_key=True),
        Column("user_id", Uuid, ForeignKey("users.id"), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
        Column("last_activity_at", DateTime(timezone=True), nullable=False),
        Column("absolute_expires_at", DateTime(timezone=True), nullable=False),
        Column("revoked_at", DateTime(timezone=True)),
        Column("revocation_reason", Text),
        CheckConstraint(
            "created_at <= last_activity_at AND last_activity_at < absolute_expires_at "
            "AND (revoked_at IS NULL OR revoked_at >= created_at)",
            name="ck_auth_sessions_times",
        ),
        CheckConstraint(
            "(revoked_at IS NULL) = (revocation_reason IS NULL)",
            name="ck_auth_sessions_revocation",
        ),
        Index(
            "ix_auth_sessions_unrevoked_user",
            "user_id",
            postgresql_where=text("revoked_at IS NULL"),
        ),
        Index("ix_auth_sessions_expiry", "absolute_expires_at", "id"),
    )


class RefreshToken(AuthBase):
    __table__ = Table(
        "refresh_tokens",
        AuthBase.metadata,
        Column("token_digest", LargeBinary, primary_key=True),
        Column(
            "session_id",
            Uuid,
            ForeignKey("authentication_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("issued_at", DateTime(timezone=True), nullable=False),
        Column("consumed_at", DateTime(timezone=True)),
        CheckConstraint(
            "octet_length(token_digest) = 32", name="ck_refresh_digest_length"
        ),
        CheckConstraint("consumed_at >= issued_at", name="ck_refresh_consumed_time"),
        Index("ix_refresh_session", "session_id"),
        Index(
            "uq_refresh_current_session",
            "session_id",
            unique=True,
            postgresql_where=text("consumed_at IS NULL"),
        ),
    )


class LoginRateState(AuthBase):
    __table__ = Table(
        "login_rate_state",
        AuthBase.metadata,
        Column("scope", Text, primary_key=True),
        Column("key_digest", LargeBinary, primary_key=True),
        Column("blocked_until", DateTime(timezone=True)),
        Column("cleanup_after", DateTime(timezone=True), nullable=False),
        CheckConstraint("scope IN ('SOURCE', 'PAIR')", name="ck_login_rate_scope"),
        CheckConstraint(
            "octet_length(key_digest) = 32", name="ck_login_rate_digest_length"
        ),
        Index("ix_login_rate_cleanup", "cleanup_after"),
    )


class LoginRateEvent(AuthBase):
    __table__ = Table(
        "login_rate_events",
        AuthBase.metadata,
        Column("id", BigInteger, primary_key=True),
        Column("scope", Text, nullable=False),
        Column("key_digest", LargeBinary, nullable=False),
        Column("occurred_at", DateTime(timezone=True), nullable=False),
        ForeignKeyConstraint(
            ["scope", "key_digest"],
            ["login_rate_state.scope", "login_rate_state.key_digest"],
            ondelete="CASCADE",
        ),
        Index("ix_login_rate_events_window", "scope", "key_digest", "occurred_at"),
    )


class AdminGuard(AuthBase):
    __table__ = Table(
        "admin_guard",
        AuthBase.metadata,
        Column("id", Integer, primary_key=True, autoincrement=False),
        CheckConstraint("id = 1", name="ck_admin_guard_id"),
    )


class AuditLog(AuthBase):
    __table__ = Table(
        "audit_logs",
        AuthBase.metadata,
        Column("id", Uuid, primary_key=True),
        Column("actor_user_id", Uuid, ForeignKey("users.id")),
        Column("target_user_id", Uuid, ForeignKey("users.id")),
        Column("actor_kind", Text, nullable=False),
        Column("operator_ref", String(192)),
        Column("action", Text, nullable=False),
        Column("occurred_at", DateTime(timezone=True), nullable=False),
        Column("outcome", Text, nullable=False),
        Column("reason_code", Text),
        Column("case_id", Uuid),
        Column("xray_image_id", Uuid),
        Column("previous_xray_image_id", Uuid),
        Column("report_version_id", Uuid),
        CheckConstraint(
            "actor_kind IN ('USER', 'OPERATOR', 'SYSTEM')", name="ck_audit_actor_kind"
        ),
        CheckConstraint(
            "actor_kind = 'USER' OR actor_user_id IS NULL", name="ck_audit_actor_user"
        ),
        CheckConstraint(
            "operator_ref IS NULL OR (actor_kind = 'OPERATOR' AND actor_user_id IS NULL "
            "AND operator_ref ~ '^(windows-sid:S-[0-9]+(-[0-9]+)+|posix-euid:[0-9]+)$')",
            name="ck_audit_operator_ref",
        ),
        CheckConstraint(
            "action IN ('LOGIN', 'LOGIN_RATE_LIMITED', 'REFRESH', 'LOGOUT', 'SESSION_REVOKED', "
            "'PASSWORD_CHANGED', 'PASSWORD_RESET', 'BOOTSTRAP', 'USER_CREATED', 'USER_UPDATED', "
            "'ROLE_CHANGED', 'USER_LOCKED', 'USER_UNLOCKED', 'ACCESS_DENIED', "
            "'CASE_CREATED', 'CASE_ACCESS_GRANTED', 'CASE_ACCESS_REVOKED', "
            "'DOCTOR_REPORT_DRAFT_SAVED', 'DOCTOR_REPORT_CONFIRMED', "
            "'DOCTOR_REPORT_EXPORTED', 'CONSULTATION_CREATED', "
            "'CONSULTATION_LINKED', 'CONSULTATION_STARTED', "
            "'CONSULTATION_JOIN_ALLOWED', 'CONSULTATION_JOIN_DENIED', "
            "'CONSULTATION_OUTCOME_SAVED', 'CONSULTATION_COMPLETED', "
            "'XRAY_UPLOAD', 'XRAY_REPLACE', 'XRAY_CONTENT_READ', 'XRAY_ANALYZE', 'XRAY_RETRY', "
            "'REPORT_GENERATE', 'REPORT_REGENERATE', 'REPORT_EXPORT', 'REPORT_ACCESS_DENIED')",
            name="ck_audit_action",
        ),
        CheckConstraint(
            "outcome IN ('SUCCESS', 'FAILURE', 'DENIED')", name="ck_audit_outcome"
        ),
        CheckConstraint(
            "report_version_id IS NULL OR action IN ('REPORT_GENERATE', 'REPORT_REGENERATE', "
            "'REPORT_EXPORT', 'REPORT_ACCESS_DENIED')",
            name="ck_audit_report_version_action",
        ),
        CheckConstraint(
            "action NOT IN ('DOCTOR_REPORT_DRAFT_SAVED', 'DOCTOR_REPORT_CONFIRMED', "
            "'DOCTOR_REPORT_EXPORTED', 'CONSULTATION_CREATED', 'CONSULTATION_LINKED', "
            "'CONSULTATION_STARTED', 'CONSULTATION_JOIN_ALLOWED', "
            "'CONSULTATION_JOIN_DENIED', 'CONSULTATION_OUTCOME_SAVED', "
            "'CONSULTATION_COMPLETED') OR case_id IS NOT NULL",
            name="ck_audit_consultation_case_action",
        ),
        Index("ix_audit_logs_time", text("occurred_at DESC"), text("id DESC")),
    )
