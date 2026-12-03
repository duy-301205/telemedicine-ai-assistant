from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from secrets import token_hex
from threading import Event

import pytest
from pwdlib import PasswordHash
from sqlalchemy import event, select, text, update

from app.db.auth_models import AuditLog, User
from app.main import app
from tests.auth_fixtures import credentials, expect, secrets_absent
from tests.test_auth_audit import install_audit_failure

pytest_plugins = ("tests.auth_fixtures",)
PATH = "/api/auth/change-password"


def change(http, access, current, new):
    return http.request(
        "POST",
        PATH,
        access=access,
        json={"current_password": current, "new_password": new},
    )


def test_production_change_password_operation_schema():
    doc = app.openapi()
    operation = doc["paths"][PATH]["post"]
    assert operation["operationId"] == "changeOwnPassword"
    assert {"204", "400", "401", "403", "422", "503"} <= set(operation["responses"])
    assert "content" not in operation["responses"]["204"]
    body = doc["components"]["schemas"]["ChangePasswordRequest"]
    assert set(body["required"]) == {"current_password", "new_password"}
    assert body["additionalProperties"] is False
    assert body["properties"]["new_password"]["minLength"] == 8


def test_empty_current_password_is_failed_verification(auth_http, auth_user):
    _, email, password = auth_user()
    access, _, _ = credentials(expect(auth_http.login(email, password), 200))
    rejected = expect(
        change(auth_http, access, "", f"A!{token_hex(16)}z"),
        400,
        "CURRENT_PASSWORD_INVALID",
    )
    assert "Set-Cookie" not in rejected.headers


@pytest.mark.parametrize("role", ["ADMIN", "STAFF"])
def test_restricted_sessions_change_password_and_reauthenticate(
    auth_http, auth_user, role
):
    _, email, old = auth_user(role, temporary=True)
    sessions = [credentials(expect(auth_http.login(email, old), 200)) for _ in range(2)]
    access, cookie, _ = sessions[0]
    expect(
        auth_http.request("GET", "/api/auth/me", access=access),
        403,
        "PASSWORD_CHANGE_REQUIRED",
    )
    renewed = expect(
        auth_http.request("POST", "/api/auth/refresh", refresh=cookie), 200
    )
    first, first_cookie, _ = credentials(renewed)
    assert renewed.json()["must_change_password"] is True
    new = f" A!{token_hex(18)}z "
    changed = expect(change(auth_http, first, old, new), 204)
    assert changed.content == b""
    assert "Max-Age=0" in changed.headers["Set-Cookie"]
    for token, refresh in [(first, first_cookie), sessions[1][:2]]:
        expect(auth_http.request("GET", "/api/auth/me", access=token), 401)
        expect(auth_http.request("POST", "/api/auth/refresh", refresh=refresh), 401)
    expect(auth_http.login(email, old), 401, "INVALID_CREDENTIALS")
    profile_grant = expect(auth_http.login(email, new), 200)
    assert profile_grant.json()["must_change_password"] is False
    profile = expect(
        auth_http.request("GET", "/api/auth/me", access=credentials(profile_grant)[0]),
        200,
    )
    assert profile.json()["role"] == role


def test_change_password_rejects_extra_fields_without_echo(
    auth_http, auth_user, caplog
):
    _, email, password = auth_user()
    access, _, _ = credentials(expect(auth_http.login(email, password), 200))
    marker = token_hex(16)
    result = expect(
        auth_http.request(
            "POST",
            PATH,
            access=access,
            json={
                "current_password": password,
                "new_password": marker,
                "role": "ADMIN",
            },
        ),
        422,
        "VALIDATION_ERROR",
    )
    assert "Set-Cookie" not in result.headers
    expect(auth_http.request("GET", "/api/auth/me", access=access), 200)
    secrets_absent((marker, password, access), result.text, caplog.text)


def test_change_password_audit_error_rolls_back_hash_and_all_sessions(
    auth_http, auth_schema, auth_user, caplog
):
    uid, email, password = auth_user(temporary=True)
    old_sessions = [
        credentials(expect(auth_http.login(email, password), 200)) for _ in range(2)
    ]
    marker = token_hex(16)
    install_audit_failure(auth_schema, "PASSWORD_CHANGED", marker)
    candidate = f"A!{token_hex(16)}z"
    denied = expect(
        change(auth_http, old_sessions[0][0], password, candidate),
        503,
        "SERVICE_UNAVAILABLE",
    )
    assert "Set-Cookie" not in denied.headers
    for _, cookie, _ in old_sessions:
        assert (
            expect(
                auth_http.request("POST", "/api/auth/refresh", refresh=cookie), 200
            ).json()["must_change_password"]
            is True
        )
    expect(auth_http.login(email, candidate), 401, "INVALID_CREDENTIALS")
    expect(auth_http.login(email, password), 200)
    with auth_schema.connect() as conn:
        assert (
            conn.scalar(select(User.must_change_password).where(User.id == uid)) is True
        )
        assert (
            conn.scalar(
                select(AuditLog.id).where(AuditLog.action == "PASSWORD_CHANGED")
            )
            is None
        )
    secrets_absent((marker, password, candidate), denied.text, caplog.text)


def test_change_password_saturation_refuses_before_db_checkout(
    auth_http, auth_schema, auth_user
):
    _, email, password = auth_user()
    access, _, _ = credentials(expect(auth_http.login(email, password), 200))
    runtime = auth_http.app.state.auth_runtime
    checkouts = 0

    def checked_out(*_):
        nonlocal checkouts
        checkouts += 1

    event.listen(auth_schema, "checkout", checked_out)
    try:
        with ExitStack() as held:
            for _ in range(runtime.config.verifier_slots_per_worker):
                held.enter_context(runtime.limiter.verifier())
            denied = expect(
                change(auth_http, access, password, f"A!{token_hex(16)}z"),
                503,
                "SERVICE_UNAVAILABLE",
            )
            assert "Set-Cookie" not in denied.headers
            assert checkouts == 0
    finally:
        event.remove(auth_schema, "checkout", checked_out)
    expect(change(auth_http, access, password, f"A!{token_hex(16)}z"), 204)


def test_change_password_rejects_stale_verified_hash_even_when_session_still_live(
    auth_http,
    auth_schema,
    auth_user,
    monkeypatch,
):
    uid, email, password = auth_user()
    access, _, _ = credentials(expect(auth_http.login(email, password), 200))
    replacement = PasswordHash.recommended().hash(f"A!{token_hex(16)}z")
    checked, resume = Event(), Event()
    original = PasswordHash.verify

    def pause(hasher, candidate, encoded):
        verified = original(hasher, candidate, encoded)
        if verified:
            checked.set()
            if not resume.wait(5):
                raise RuntimeError("Password change synchronization timed out")
        return verified

    monkeypatch.setattr(PasswordHash, "verify", pause)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(
            change, auth_http, access, password, f"A!{token_hex(16)}z"
        )
        try:
            assert checked.wait(4)
            with auth_schema.begin() as conn:
                conn.execute(
                    update(User).where(User.id == uid).values(password_hash=replacement)
                )
        finally:
            resume.set()
        rejected = expect(pending.result(timeout=7), 400, "CURRENT_PASSWORD_INVALID")
    assert "Set-Cookie" not in rejected.headers
    expect(auth_http.request("GET", "/api/auth/me", access=access), 200)
    with auth_schema.connect() as conn:
        if conn.scalar(select(User.password_hash).where(User.id == uid)) != replacement:
            pytest.fail("Concurrent credential update was overwritten", pytrace=False)
        assert (
            conn.scalar(
                text("SELECT count(*) FROM audit_logs WHERE action='PASSWORD_CHANGED'")
            )
            == 0
        )
