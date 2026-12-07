from alembic import op
from sqlalchemy import Column, Uuid

revision = "0006_report_audit"
down_revision = "0005_report_generation"
branch_labels = None
depends_on = None

_PREVIOUS = (
    "'LOGIN', 'LOGIN_RATE_LIMITED', 'REFRESH', 'LOGOUT', 'SESSION_REVOKED', "
    "'PASSWORD_CHANGED', 'PASSWORD_RESET', 'BOOTSTRAP', 'USER_CREATED', "
    "'USER_UPDATED', 'ROLE_CHANGED', 'USER_LOCKED', 'USER_UNLOCKED', 'ACCESS_DENIED', "
    "'CASE_CREATED', 'CASE_ACCESS_GRANTED', 'CASE_ACCESS_REVOKED', "
    "'XRAY_UPLOAD', 'XRAY_REPLACE', 'XRAY_CONTENT_READ', 'XRAY_ANALYZE', 'XRAY_RETRY'"
)
_REPORT = (
    "'REPORT_GENERATE', 'REPORT_REGENERATE', 'REPORT_EXPORT', 'REPORT_ACCESS_DENIED'"
)


def _set_actions(actions: str) -> None:
    op.drop_constraint("ck_audit_action", "audit_logs", type_="check")
    op.create_check_constraint(
        "ck_audit_action", "audit_logs", f"action IN ({actions})"
    )


def upgrade() -> None:
    op.add_column("audit_logs", Column("report_version_id", Uuid))
    _set_actions(f"{_PREVIOUS}, {_REPORT}")
    op.create_check_constraint(
        "ck_audit_report_version_action",
        "audit_logs",
        f"report_version_id IS NULL OR action IN ({_REPORT})",
    )


def downgrade() -> None:
    op.execute("LOCK TABLE audit_logs IN ACCESS EXCLUSIVE MODE")
    op.execute(f"""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM audit_logs
                WHERE action IN ({_REPORT}) OR report_version_id IS NOT NULL
            ) THEN
                RAISE EXCEPTION 'Downgrade would discard report audit data';
            END IF;
        END;
        $$
    """)
    op.drop_constraint("ck_audit_report_version_action", "audit_logs", type_="check")
    _set_actions(_PREVIOUS)
    op.drop_column("audit_logs", "report_version_id")
