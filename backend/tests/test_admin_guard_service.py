import getpass
import warnings
from secrets import token_hex

import pytest
from fastapi import Request
from sqlalchemy import select, text, update

from app.core.auth_http import auth_error
from app.db.auth_models import AuditLog, User
from app.modules.authentication import cli
from app.modules.authentication.access_tokens import (
    AccessTokenError,
    verify_access_token,
)
from app.modules.authentication.credentials import verify_password
from app.modules.users.admin_guard import AdminGuardError, lock_admin_guard
from tests import test_auth_audit as audit_cases
from tests import test_bootstrap as bootstrap_cases
from tests.auth_fixtures import secrets_absent, simultaneous
from tests.test_session_service import auth_http as session_http  # noqa: F401
from tests.test_session_service import sessions  # noqa: F401

pytest_plugins = ("tests.auth_fixtures", "tests.test_bootstrap")
test_a1_bootstrap_principal_not_self_declared = (
    bootstrap_cases.test_a1_bootstrap_principal_not_self_declared
)
test_a5_2_bootstrap_audit_failure_rolls_back = (
    audit_cases.test_a5_2_bootstrap_audit_failure_rolls_back
)


@pytest.fixture
def auth_http(request, auth_schema, auth_config, auth_clock):
    http = request.getfixturevalue("session_http")

    @http.app.get("/api/admin/audit-logs")
    def bootstrap_audit(request: Request):
        # Narrow test bridge for the A1 presentation assertion until T023.
        try:
            principal = verify_access_token(
                auth_config,
                request.headers.get("authorization", "").removeprefix("Bearer "),
                now=auth_clock(),
            )
        except AccessTokenError:
            return auth_error("AUTHENTICATION_REQUIRED")
        with auth_schema.connect() as conn:
            user = conn.execute(
                select(User.role, User.status, User.must_change_password).where(
                    User.id == principal.user_id
                )
            ).one_or_none()
            if user != ("ADMIN", "ACTIVE", False):
                return auth_error("ACCESS_DENIED")
            result = conn.execute(
                select(AuditLog.action, AuditLog.operator_ref).where(
                    AuditLog.action == "BOOTSTRAP"
                ),
            ).all()
        return {
            "items": [
                {"action": item.action, "actor": {"operator_ref": item.operator_ref}}
                for item in result
            ]
        }

    return http


@pytest.mark.parametrize("option", ["--password", "--operator-ref"])
def test_cli_rejects_self_declared_arguments_without_echo(monkeypatch, capsys, option):
    marker = token_hex(19)

    def forbidden_prompt(_prompt):
        pytest.fail(
            "Unsupported CLI arguments triggered a credential prompt", pytrace=False
        )

    monkeypatch.setattr("builtins.input", forbidden_prompt)
    assert cli.main(["bootstrap-admin", option, marker]) == 2
    captured = capsys.readouterr()
    secrets_absent((marker,), captured.out, captured.err)


def test_cli_refuses_echo_fallback_before_db_mutation(
    monkeypatch, invoke_bootstrap, auth_schema, capsys
):
    monkeypatch.setattr("builtins.input", lambda _prompt: "synthetic@example.com")

    def no_tty(_prompt):
        warnings.warn(
            "Synthetic terminal fallback", getpass.GetPassWarning, stacklevel=1
        )
        pytest.fail("Echo fallback allowed password entry", pytrace=False)

    monkeypatch.setattr("getpass.getpass", no_tty)
    assert invoke_bootstrap.main(["bootstrap-admin"]) == 1
    with auth_schema.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM users")) == 0
    captured = capsys.readouterr()
    assert "secure input unavailable" in captured.err


def test_bootstrap_normalizes_email_and_stores_only_temporary_argon2_hash(auth_schema):
    password = f" A!{token_hex(12)}z "
    user = cli.bootstrap_admin(
        auth_schema, email="  FIRST@Example.COM ", password=password
    )
    with auth_schema.connect() as conn:
        row = conn.execute(
            select(
                User.email,
                User.password_hash,
                User.role,
                User.status,
                User.must_change_password,
            ).where(User.id == user)
        ).one()
        audited_target = conn.scalar(
            select(AuditLog.target_user_id).where(AuditLog.action == "BOOTSTRAP")
        )
    assert (row.email, row.role, row.status, row.must_change_password) == (
        "first@example.com",
        "ADMIN",
        "ACTIVE",
        True,
    )
    assert row.password_hash.startswith("$argon2id$")
    assert verify_password(password, row.password_hash).valid
    assert not verify_password(password.strip(), row.password_hash).valid
    assert audited_target == user


def test_bootstrap_rejects_duplicate_email_without_audit_or_role_change(
    auth_schema, auth_user
):
    user, email, _ = auth_user("STAFF")
    with pytest.raises(AdminGuardError, match="^SERVICE_UNAVAILABLE$"):
        cli.bootstrap_admin(
            auth_schema, email=f" {email.upper()} ", password=f"A!{token_hex(12)}z"
        )
    with auth_schema.connect() as conn:
        assert conn.execute(select(User.id, User.role)).all() == [(user, "STAFF")]
        assert conn.scalar(text("SELECT count(*) FROM audit_logs")) == 0


@pytest.mark.parametrize("action", ["demote", "lock"])
def test_guard_rejects_removal_of_only_active_admin(auth_schema, auth_user, action):
    admin, _, _ = auth_user("ADMIN")
    auth_user("ADMIN", status="LOCKED")
    with auth_schema.begin() as conn:
        guard = lock_admin_guard(conn)
        with pytest.raises(AdminGuardError, match="^LAST_ACTIVE_ADMIN$"):
            guard.ensure_active_admin_after(
                admin,
                role="STAFF" if action == "demote" else "ADMIN",
                status="ACTIVE" if action == "demote" else "LOCKED",
            )


@pytest.mark.parametrize("attempt", range(10))
def test_guard_serializes_competing_admin_lock_and_demotion(
    auth_schema, auth_user, attempt
):
    first, _, _ = auth_user("ADMIN")
    second, _, _ = auth_user("ADMIN")

    def change(target, role, status):
        with auth_schema.begin() as conn:
            guard = lock_admin_guard(conn)
            conn.execute(
                select(User.id).where(User.id == target).with_for_update()
            ).one()
            try:
                guard.ensure_active_admin_after(target, role=role, status=status)
            except AdminGuardError as error:
                return error.code
            conn.execute(
                update(User).where(User.id == target).values(role=role, status=status)
            )
            return "APPLIED"

    results = simultaneous(
        lambda: change(first, "ADMIN", "LOCKED"),
        lambda: change(second, "STAFF", "ACTIVE"),
    )
    assert sorted(results) == ["APPLIED", "LAST_ACTIVE_ADMIN"]
    with auth_schema.connect() as conn:
        assert (
            conn.scalar(
                text(
                    "SELECT count(*) FROM users WHERE role='ADMIN' AND status='ACTIVE'"
                )
            )
            == 1
        )


def test_guard_rejects_snapshot_isolation_and_missing_lock_row(auth_schema):
    with auth_schema.connect().execution_options(
        isolation_level="REPEATABLE READ"
    ) as conn:
        with (
            conn.begin(),
            pytest.raises(AdminGuardError, match="^SERVICE_UNAVAILABLE$"),
        ):
            lock_admin_guard(conn)
    with auth_schema.begin() as conn:
        conn.execute(text("DELETE FROM admin_guard"))
        with pytest.raises(AdminGuardError, match="^SERVICE_UNAVAILABLE$"):
            lock_admin_guard(conn)
