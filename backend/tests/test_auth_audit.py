from concurrent.futures import ThreadPoolExecutor
from secrets import token_hex
from threading import Event

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import OperationalError

from tests.auth_fixtures import credentials, expect, secrets_absent
from tests.test_admin_users import USERS, user_payload
from tests.test_bootstrap import run_cli
from tests.test_password_changes import change, reset

pytest_plugins = ("tests.auth_fixtures", "tests.test_bootstrap")


def install_audit_failure(engine, action, marker):
    # Both arguments come from constant action labels or hex generated in this test.
    assert action.isascii() and action.replace("_", "").isalpha()
    assert marker.isascii() and marker.isalnum()
    with engine.begin() as conn:
        conn.execute(
            text(f"""
            CREATE FUNCTION reject_audit_test() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                IF NEW.action = '{action}' THEN
                    RAISE EXCEPTION '{marker}';
                END IF;
                RETURN NEW;
            END;
            $$;
        """)
        )
        conn.execute(
            text("""
            CREATE TRIGGER reject_audit_test BEFORE INSERT ON audit_logs
            FOR EACH ROW EXECUTE FUNCTION reject_audit_test();
        """)
        )


def admin_token(http, create_user):
    _, email, password = create_user("ADMIN")
    return credentials(expect(http.login(email, password), 200))[0]


def test_a5_1_audit_action_outcomes_are_generated_and_filtered(
    auth_http,
    auth_user,
    caplog,
    auth_env,
    invoke_bootstrap,
    monkeypatch,
):
    bootstrap_password = f"A!{token_hex(12)}z"

    def prompt(*_args, **_kwargs):
        return bootstrap_password

    monkeypatch.setattr("builtins.input", lambda _prompt: "bootstrap@example.com")
    monkeypatch.setattr("getpass.getpass", prompt)
    if callable(getattr(invoke_bootstrap, "getpass", None)):
        monkeypatch.setattr(invoke_bootstrap, "getpass", prompt)
    assert run_cli(invoke_bootstrap) == 0
    admin = admin_token(auth_http, auth_user)
    target, email, password = auth_user()
    access, cookie, _ = credentials(expect(auth_http.login(email, password), 200))
    rotated = expect(
        auth_http.request("POST", "/api/auth/refresh", refresh=cookie), 200
    )
    access, rotated_cookie, _ = credentials(rotated)
    expect(auth_http.request("GET", "/api/admin/audit-logs", access=access), 403)
    expect(auth_http.request("POST", "/api/auth/refresh", refresh=cookie), 401)
    expect(auth_http.request("POST", "/api/auth/logout", refresh=rotated_cookie), 204)
    for _ in range(5):
        expect(auth_http.login(email, password + "x"), 401)
    expect(auth_http.login(email, password), 429)
    access, cookie, _ = credentials(
        expect(auth_http.login(email, password, peer="192.0.2.2"), 200)
    )
    expect(auth_http.request("POST", "/api/auth/logout", refresh=cookie), 204)
    access, _, _ = credentials(
        expect(auth_http.login(email, password, peer="192.0.2.3"), 200)
    )
    replacement = f"A!{token_hex(12)}z"
    expect(change(auth_http, access, password, replacement), 204)
    expect(reset(auth_http, admin, target, password), 204)
    expect(
        auth_http.request(
            "POST", USERS, access=admin, json=user_payload("created@example.com")
        ),
        201,
    )
    for method, suffix, payload in (
        ("PATCH", "", {"display_name": "Renamed"}),
        ("PATCH", "", {"role": "STAFF"}),
        ("POST", "/lock", None),
        ("POST", "/unlock", None),
    ):
        expect(
            auth_http.request(
                method,
                f"{USERS}/{target}{suffix}",
                access=admin,
                **({"json": payload} if payload else {}),
            ),
            200,
        )
    for role in ("STAFF", "DOCTOR"):
        _, role_email, role_password = auth_user(role)
        token, _, _ = credentials(
            expect(auth_http.login(role_email, role_password), 200)
        )
        expect(auth_http.request("GET", "/api/admin/audit-logs", access=token), 403)
    response = expect(
        auth_http.request(
            "GET", "/api/admin/audit-logs", access=admin, params={"page_size": 100}
        ),
        200,
    )
    items = response.json()["items"]
    assert {
        "BOOTSTRAP",
        "LOGIN",
        "LOGIN_RATE_LIMITED",
        "REFRESH",
        "LOGOUT",
        "SESSION_REVOKED",
        "PASSWORD_CHANGED",
        "PASSWORD_RESET",
        "USER_CREATED",
        "USER_UPDATED",
        "ROLE_CHANGED",
        "USER_LOCKED",
        "USER_UNLOCKED",
        "ACCESS_DENIED",
    } <= {item["action"] for item in items}
    assert {"SUCCESS", "FAILURE", "DENIED"} <= {item["outcome"] for item in items}
    assert all(
        set(item) == {"id", "actor", "target", "action", "timestamp", "outcome"}
        for item in items
    )
    secrets_absent(
        (
            password,
            replacement,
            bootstrap_password,
            cookie,
            rotated_cookie,
            access,
            admin,
            *[value for name, value in auth_env.items() if name.endswith("_HEX")],
        ),
        response.text,
        caplog.text,
    )


@pytest.mark.parametrize(
    "action",
    [
        "USER_CREATED",
        "USER_UPDATED",
        "ROLE_CHANGED",
        "USER_LOCKED",
        "USER_UNLOCKED",
        "PASSWORD_CHANGED",
        "PASSWORD_RESET",
    ],
)
def test_a5_2_required_audit_failure_rolls_back_mutation(
    auth_http,
    auth_user,
    auth_schema,
    action,
    caplog,
):
    admin = admin_token(auth_http, auth_user)
    target, email, password = auth_user(
        status="LOCKED" if action == "USER_UNLOCKED" else "ACTIVE"
    )
    access = None
    if action == "PASSWORD_CHANGED":
        access, _, _ = credentials(expect(auth_http.login(email, password), 200))
    query = text(
        "SELECT id, display_name, role, status, password_hash, must_change_password "
        "FROM users ORDER BY id"
    )
    with auth_schema.connect() as conn:
        before = conn.execute(query).all()
    marker = token_hex(16)
    install_audit_failure(auth_schema, action, marker)
    path = f"{USERS}/{target}"
    if action == "PASSWORD_CHANGED":
        result = change(auth_http, access, password, f"A!{token_hex(12)}z")
    elif action == "PASSWORD_RESET":
        result = reset(auth_http, admin, target, f"A!{token_hex(12)}z")
    else:
        method, url, payload = {
            "USER_CREATED": ("POST", USERS, user_payload("rollback@example.com")),
            "USER_UPDATED": ("PATCH", path, {"display_name": "New"}),
            "ROLE_CHANGED": ("PATCH", path, {"role": "STAFF"}),
            "USER_LOCKED": ("POST", path + "/lock", None),
            "USER_UNLOCKED": ("POST", path + "/unlock", None),
        }[action]
        result = auth_http.request(
            method, url, access=admin, **({"json": payload} if payload else {})
        )
    expect(result, 503, "SERVICE_UNAVAILABLE")
    with auth_schema.connect() as conn:
        if conn.execute(query).all() != before:
            pytest.fail("Audit failure did not roll back mutation", pytrace=False)
    secrets_absent((marker, password), result.text, caplog.text)


def test_a5_2_bootstrap_audit_failure_rolls_back(
    invoke_bootstrap, auth_schema, monkeypatch, capsys
):
    marker = token_hex(16)
    install_audit_failure(auth_schema, "BOOTSTRAP", marker)
    monkeypatch.setattr("builtins.input", lambda _prompt: "bootstrap@example.com")
    password = f"A!{token_hex(12)}z"

    def prompt(*_args, **_kwargs):
        return password

    monkeypatch.setattr("getpass.getpass", prompt)
    if callable(getattr(invoke_bootstrap, "getpass", None)):
        monkeypatch.setattr(invoke_bootstrap, "getpass", prompt)
    assert run_cli(invoke_bootstrap) != 0
    with auth_schema.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM users")) == 0
    captured = capsys.readouterr()
    secrets_absent((marker, password), captured.out, captured.err)


@pytest.mark.parametrize("operation,status", [("logout", 204), ("reuse", 401)])
def test_s1_audit_savepoint_failure_still_commits_and_blocks_refresh(
    auth_http,
    auth_user,
    auth_schema,
    operation,
    status,
    caplog,
):
    _, email, password = auth_user()
    access, original, session = credentials(
        expect(auth_http.login(email, password), 200)
    )
    current = original
    if operation == "reuse":
        access, current, _ = credentials(
            expect(
                auth_http.request("POST", "/api/auth/refresh", refresh=original), 200
            )
        )
    marker = token_hex(16)
    action = "LOGOUT" if operation == "logout" else "SESSION_REVOKED"
    install_audit_failure(auth_schema, action, marker)
    at_savepoint = Event()
    competitor_attempted_lock = Event()
    release = Event()
    owners = []

    def rollback_savepoint(connection, *_):
        owners.append(connection)
        at_savepoint.set()
        if not release.wait(5):
            raise RuntimeError("Revocation synchronization timeout")

    def before_sql(connection, _cursor, statement, _params, _ctx, _many):
        if owners and connection is not owners[0] and "for update" in statement.lower():
            competitor_attempted_lock.set()

    endpoint = "logout" if operation == "logout" else "refresh"
    event.listen(auth_schema, "rollback_savepoint", rollback_savepoint)
    event.listen(auth_schema, "before_cursor_execute", before_sql)
    try:
        with ThreadPoolExecutor(max_workers=2) as workers:
            pending = workers.submit(
                auth_http.request, "POST", f"/api/auth/{endpoint}", refresh=original
            )
            try:
                assert at_savepoint.wait(5), (
                    "Revocation did not isolate audit in a savepoint"
                )
                competing = workers.submit(
                    auth_http.request, "POST", "/api/auth/refresh", refresh=current
                )
                assert competitor_attempted_lock.wait(4), (
                    "Refresh did not reach its row lock"
                )
            finally:
                release.set()
            result = expect(pending.result(timeout=10), status)
            rejected = expect(competing.result(timeout=10), 401)
    finally:
        event.remove(auth_schema, "rollback_savepoint", rollback_savepoint)
        event.remove(auth_schema, "before_cursor_execute", before_sql)
    assert "access_token" not in rejected.json()
    expect(auth_http.request("GET", "/api/auth/me", access=access), 401)
    with auth_schema.connect() as conn:
        assert (
            conn.scalar(
                text("SELECT revoked_at FROM authentication_sessions WHERE id=:id"),
                {"id": session},
            )
            is not None
        )
    assert any(
        record.levelname in {"WARNING", "ERROR", "CRITICAL"}
        for record in caplog.records
    )
    secrets_absent((marker, original, current, access), result.text, caplog.text)


@pytest.mark.parametrize("operation", ["logout", "reuse"])
@pytest.mark.parametrize("phase", ["commit", "connection"])
def test_s1_uncertain_revocation_does_not_change_cookie(
    auth_http,
    auth_user,
    auth_schema,
    operation,
    phase,
    caplog,
    monkeypatch,
):
    _, email, password = auth_user()
    _, cookie, _ = credentials(expect(auth_http.login(email, password), 200))
    endpoint = "logout" if operation == "logout" else "refresh"
    if operation == "reuse":
        expect(auth_http.request("POST", "/api/auth/refresh", refresh=cookie), 200)
    marker = token_hex(16)

    def fail(*_args):
        raise OperationalError(
            None, None, RuntimeError(marker), connection_invalidated=True
        )

    committed = Event()
    writing_revocation = Event()

    def mark_write(_conn, _cursor, statement, _params, _ctx, _many):
        sql = " ".join(statement.lower().replace('"', "").split())
        if sql.startswith("update authentication_sessions") and "revoked_at" in sql:
            writing_revocation.set()

    real_commit = auth_schema.dialect.do_commit

    def lose_commit_ack(connection):
        real_commit(connection)
        if writing_revocation.is_set() and not committed.is_set():
            committed.set()
            fail()

    if phase == "commit":
        event.listen(auth_schema, "before_cursor_execute", mark_write)
        monkeypatch.setattr(auth_schema.dialect, "do_commit", lose_commit_ack)
    else:
        event.listen(auth_schema.pool, "checkout", fail)
    try:
        response = expect(
            auth_http.request("POST", f"/api/auth/{endpoint}", refresh=cookie),
            503,
            "SERVICE_UNAVAILABLE",
        )
    finally:
        if phase == "commit":
            event.remove(auth_schema, "before_cursor_execute", mark_write)
        else:
            event.remove(auth_schema.pool, "checkout", fail)
    if phase == "commit":
        assert committed.is_set()
    assert "Set-Cookie" not in response.headers
    secrets_absent((marker, cookie), response.text, caplog.text)


def test_a5_1_canaries_absent_from_error_profile_audit_and_logs(
    auth_http,
    auth_user,
    auth_schema,
    caplog,
    auth_env,
):
    admin = admin_token(auth_http, auth_user)
    target, email, password = auth_user()
    access, refresh, _ = credentials(expect(auth_http.login(email, password), 200))
    medical_marker = token_hex(20)
    with auth_schema.connect() as conn:
        phc = conn.scalar(
            text("SELECT password_hash FROM users WHERE id=:id"), {"id": target}
        )
    validation = expect(
        auth_http.request(
            "POST",
            "/api/auth/change-password",
            access=access,
            json={
                "current_password": password,
                "new_password": f"A!{token_hex(12)}z",
                "clinical_note": medical_marker,
            },
        ),
        422,
        "VALIDATION_ERROR",
    )
    profile = expect(auth_http.request("GET", "/api/auth/me", access=access), 200)
    audit = expect(auth_http.request("GET", "/api/admin/audit-logs", access=admin), 200)
    secrets_absent(
        (
            password,
            phc,
            refresh,
            access,
            medical_marker,
            auth_env["AUTH_JWT_KEY_HEX"],
            auth_env["AUTH_RATE_HMAC_KEY_HEX"],
        ),
        validation.text,
        profile.text,
        audit.text,
        caplog.text,
        *(str(response.request.url) for response in (validation, profile, audit)),
    )
