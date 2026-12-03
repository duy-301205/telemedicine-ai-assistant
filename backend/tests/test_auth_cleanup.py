import importlib
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import text

from tests.auth_fixtures import credentials, expect
from tests.test_auth_audit import admin_token

pytest_plugins = ("tests.auth_fixtures",)
AUDIT = "/api/admin/audit-logs"


@pytest.fixture
def run_cleanup(auth_schema, auth_clock, auth_env, test_database_url, monkeypatch):
    for name, value in auth_env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("DATABASE_URL", test_database_url)
    monkeypatch.setattr("app.db.probe.create_database_engine", lambda _url: auth_schema)
    cli = importlib.import_module("app.modules.audit.cli")
    if hasattr(cli, "create_database_engine"):
        monkeypatch.setattr(cli, "create_database_engine", lambda _url: auth_schema)
    monkeypatch.setattr(cli, "utc_now", auth_clock)

    def run():
        try:
            code = cli.main(["cleanup"])
        except SystemExit as exc:
            code = exc.code
        assert code in {0, None}

    return run


def insert_audit(engine, instant):
    identifier = uuid4()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO audit_logs (id, actor_kind, action, occurred_at, outcome) "
                "VALUES (:id, 'SYSTEM', 'ACCESS_DENIED', :instant, 'DENIED')"
            ),
            {"id": identifier, "instant": instant},
        )
    return identifier


def test_a5_3_exact_cutoff_before_cleanup_and_idempotent_removal(
    auth_http,
    auth_user,
    auth_schema,
    auth_clock,
    run_cleanup,
):
    access = admin_token(auth_http, auth_user)
    boundary = auth_clock() - timedelta(days=90)
    alive = insert_audit(auth_schema, boundary + timedelta(microseconds=1))
    expired = insert_audit(auth_schema, boundary)
    older = insert_audit(auth_schema, boundary - timedelta(seconds=1))

    def visible():
        response = expect(auth_http.request("GET", AUDIT, access=access), 200)
        return {entry["id"] for entry in response.json()["items"]}

    assert str(alive) in visible()
    assert {str(expired), str(older)}.isdisjoint(visible())
    for _ in range(2):
        run_cleanup()
        with auth_schema.connect() as conn:
            assert (
                conn.scalar(
                    text("SELECT count(*) FROM audit_logs WHERE id IN (:old,:older)"),
                    {"old": expired, "older": older},
                )
                == 0
            )
        assert str(alive) in visible()
    auth_clock.advance(timedelta(microseconds=1))
    assert str(alive) not in visible()


@pytest.mark.parametrize("role", ["ADMIN", "DOCTOR", "STAFF"])
@pytest.mark.parametrize("method", ["PATCH", "DELETE"])
def test_a5_3_audit_is_immutable_for_every_role(
    auth_http,
    auth_user,
    auth_schema,
    auth_clock,
    role,
    method,
):
    _, email, password = auth_user(role)
    access, _, _ = credentials(expect(auth_http.login(email, password), 200))
    item = insert_audit(auth_schema, auth_clock())
    response = auth_http.request(
        method, f"{AUDIT}/{item}", access=access, json={"outcome": "SUCCESS"}
    )
    assert response.status_code in {403, 404, 405}
    with auth_schema.connect() as conn:
        assert (
            conn.scalar(
                text("SELECT outcome FROM audit_logs WHERE id=:id"), {"id": item}
            )
            == "DENIED"
        )


@pytest.mark.parametrize("revoked", [False, True], ids=["idle", "revoked"])
def test_cleanup_retains_consumed_digest_to_absolute_deadline(
    auth_http,
    auth_user,
    auth_schema,
    auth_clock,
    run_cleanup,
    revoked,
):
    _, email, password = auth_user()
    access, first, session = credentials(expect(auth_http.login(email, password), 200))
    access, current, _ = credentials(
        expect(auth_http.request("POST", "/api/auth/refresh", refresh=first), 200)
    )
    if revoked:
        expect(auth_http.request("POST", "/api/auth/logout", refresh=current), 204)
    auth_clock.advance(timedelta(minutes=30))
    expect(auth_http.request("GET", "/api/auth/me", access=access), 401)
    expect(auth_http.request("POST", "/api/auth/refresh", refresh=current), 401)
    run_cleanup()
    with auth_schema.connect() as conn:
        assert (
            conn.scalar(
                text(
                    "SELECT consumed_at FROM refresh_tokens WHERE token_digest=:digest"
                ),
                {"digest": sha256(first.encode()).digest()},
            )
            is not None
        )
    auth_clock.advance(timedelta(hours=7, minutes=30))
    run_cleanup()
    run_cleanup()
    with auth_schema.connect() as conn:
        assert (
            conn.scalar(
                text("SELECT count(*) FROM refresh_tokens WHERE session_id=:id"),
                {"id": session},
            )
            == 0
        )
        assert (
            conn.scalar(
                text("SELECT count(*) FROM authentication_sessions WHERE id=:id"),
                {"id": session},
            )
            == 0
        )
