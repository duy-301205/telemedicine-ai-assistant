import importlib
import os
from concurrent.futures import ThreadPoolExecutor
from secrets import token_hex
from threading import Barrier

import pytest
from sqlalchemy import text

from tests.auth_fixtures import credentials, expect, secrets_absent

pytest_plugins = ("tests.auth_fixtures",)


def test_a2_1_no_public_bootstrap(auth_http_unseeded):
    assert auth_http_unseeded.request("POST", "/api/auth/bootstrap").status_code == 404
    assert "/api/auth/bootstrap" not in auth_http_unseeded.app.openapi()["paths"]


@pytest.fixture
def invoke_bootstrap(auth_schema, auth_env, test_database_url, monkeypatch):
    for name, value in auth_env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("DATABASE_URL", test_database_url)
    monkeypatch.setattr("app.db.probe.create_database_engine", lambda _url: auth_schema)
    cli = importlib.import_module("app.modules.authentication.cli")
    # Rebind an already-imported alias across fixture instances.
    if hasattr(cli, "create_database_engine"):
        monkeypatch.setattr(cli, "create_database_engine", lambda _url: auth_schema)
    return cli


def run_cli(cli):
    try:
        return cli.main(["bootstrap-admin"]) or 0
    except SystemExit as exc:
        return exc.code or 0


def test_a2_1_unprivileged_operator_cannot_write_bootstrap(
    invoke_bootstrap,
    auth_schema,
    monkeypatch,
    capsys,
):
    # Exercise the database permission boundary without relying on host users.
    with auth_schema.begin() as connection:
        connection.execute(
            text("""
            CREATE FUNCTION deny_bootstrap_test() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE insufficient_privilege USING MESSAGE = 'synthetic permission error';
            END;
            $$;
        """)
        )
        connection.execute(
            text("""
            CREATE TRIGGER deny_bootstrap_test BEFORE INSERT ON users
            FOR EACH ROW EXECUTE FUNCTION deny_bootstrap_test();
        """)
        )
    password = f"A!{token_hex(12)}z"
    monkeypatch.setattr("builtins.input", lambda _prompt: "denied@example.com")

    def prompt(*_args, **_kwargs):
        return password

    monkeypatch.setattr("getpass.getpass", prompt)
    if callable(getattr(invoke_bootstrap, "getpass", None)):
        monkeypatch.setattr(invoke_bootstrap, "getpass", prompt)
    assert run_cli(invoke_bootstrap) != 0
    with auth_schema.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM users")) == 0
    captured = capsys.readouterr()
    secrets_absent((password, "synthetic permission error"), captured.out, captured.err)


@pytest.mark.parametrize("attempt", range(10))
def test_a2_1_concurrent_bootstrap_only_creates_one_admin(
    invoke_bootstrap,
    auth_schema,
    monkeypatch,
    capsys,
    attempt,
):
    email = f"bootstrap-{attempt}@example.com"
    password = f"A!{token_hex(12)}z"
    ready = Barrier(2, timeout=5)
    monkeypatch.setattr("builtins.input", lambda _prompt: email)

    def enter_password(*_args, **_kwargs):
        ready.wait()
        return password

    monkeypatch.setattr("getpass.getpass", enter_password)
    if hasattr(invoke_bootstrap, "getpass") and callable(invoke_bootstrap.getpass):
        monkeypatch.setattr(invoke_bootstrap, "getpass", enter_password)
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(run_cli, invoke_bootstrap) for _ in range(2)]
        statuses = [future.result(timeout=15) for future in pending]
    assert statuses.count(0) == 1
    with auth_schema.connect() as conn:
        users = conn.execute(
            text("SELECT email, role, must_change_password FROM users")
        ).all()
    assert users == [(email, "ADMIN", True)]
    captured = capsys.readouterr()
    secrets_absent((password,), captured.out, captured.err)


@pytest.mark.parametrize("status", ["ACTIVE", "LOCKED"])
def test_a2_1_existing_admin_prevents_bootstrap(
    invoke_bootstrap,
    auth_schema,
    auth_user,
    monkeypatch,
    status,
):
    _, email, _ = auth_user("ADMIN", status=status)
    monkeypatch.setattr("builtins.input", lambda _prompt: "second@example.com")

    def prompt(*_args, **_kwargs):
        return f"A!{token_hex(12)}z"

    monkeypatch.setattr("getpass.getpass", prompt)
    if callable(getattr(invoke_bootstrap, "getpass", None)):
        monkeypatch.setattr(invoke_bootstrap, "getpass", prompt)
    assert run_cli(invoke_bootstrap) != 0
    with auth_schema.connect() as conn:
        assert conn.execute(text("SELECT email, status FROM users")).all() == [
            (email, status)
        ]


@pytest.mark.parametrize("principal", ["verified", "unavailable"])
def test_a1_bootstrap_principal_not_self_declared(
    invoke_bootstrap,
    auth_http,
    auth_schema,
    auth_user,
    monkeypatch,
    capsys,
    principal,
):
    password = f"A!{token_hex(12)}z"
    email = "first@example.com"
    monkeypatch.setenv("OPERATOR_REF", "self-declared-identity")
    monkeypatch.setattr("builtins.input", lambda _prompt: email)

    def prompt(*_args, **_kwargs):
        return password

    monkeypatch.setattr("getpass.getpass", prompt)
    if hasattr(invoke_bootstrap, "getpass") and callable(invoke_bootstrap.getpass):
        monkeypatch.setattr(invoke_bootstrap, "getpass", prompt)
    if principal == "unavailable":
        monkeypatch.setattr(
            "app.modules.audit.service.resolve_operator_ref", lambda: None
        )
    assert run_cli(invoke_bootstrap) == 0
    with auth_schema.connect() as conn:
        actor = conn.execute(
            text(
                "SELECT actor_kind, actor_user_id, operator_ref FROM audit_logs WHERE action='BOOTSTRAP'"
            )
        ).one()
    assert actor.actor_kind == "OPERATOR" and actor.actor_user_id is None
    if principal == "unavailable":
        assert actor.operator_ref is None
    elif os.name == "posix":
        assert actor.operator_ref == f"posix-euid:{os.geteuid()}"
    else:
        assert actor.operator_ref.startswith("windows-sid:S-")
    _, admin_email, admin_password = auth_user("ADMIN")
    access, _, _ = credentials(
        expect(auth_http.login(admin_email, admin_password), 200)
    )
    response = expect(
        auth_http.request("GET", "/api/admin/audit-logs", access=access), 200
    )
    record = next(
        item for item in response.json()["items"] if item["action"] == "BOOTSTRAP"
    )
    assert record["actor"]["operator_ref"] == actor.operator_ref
    captured = capsys.readouterr()
    secrets_absent(
        (password, "self-declared-identity"), captured.out, captured.err, response.text
    )
