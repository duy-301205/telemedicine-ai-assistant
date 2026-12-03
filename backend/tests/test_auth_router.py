from concurrent.futures import ThreadPoolExecutor
from secrets import token_hex
from threading import Event

from pwdlib import PasswordHash
from sqlalchemy import select, text, update

from app.core.auth_config import load_auth_config
from app.db.auth_models import AuditLog, User
from app.main import app
from tests.auth_fixtures import credentials, expect, secrets_absent
from tests.test_auth_audit import install_audit_failure

pytest_plugins = ("tests.auth_fixtures",)


def test_production_app_publishes_t018_operations():
    contract = app.openapi()
    paths = contract["paths"]
    assert {
        paths[f"/api/auth/{segment}"][method]["operationId"]
        for segment, method in (
            ("login", "post"),
            ("refresh", "post"),
            ("logout", "post"),
            ("me", "get"),
        )
    } == {
        "login",
        "refreshSession",
        "logout",
        "getCurrentUser",
    }
    assert paths["/api/auth/refresh"]["post"]["security"] == [{"RefreshCookie": []}]
    assert {} in paths["/api/auth/logout"]["post"]["security"]
    assert set(contract["components"]["schemas"]["TokenResponse"]["required"]) == {
        "access_token",
        "session_id",
        "token_type",
        "expires_in",
        "must_change_password",
    }


def test_https_cookie_lifecycle_and_profile_schema(auth_http, auth_env, auth_user):
    auth_env["AUTH_ORIGIN"] = "https://auth.example"
    config = load_auth_config(auth_env)
    auth_http.app.state.auth_config = config
    auth_http.origin = config.origin
    user, email, password = auth_user()
    login = expect(auth_http.login(email, password), 200)
    access, refresh, session = credentials(login)
    for attribute in (
        "Secure",
        "HttpOnly",
        "SameSite=strict",
        "Path=/api/auth",
        "Max-Age=28800",
    ):
        assert attribute in login.headers["Set-Cookie"]
    assert "Domain=" not in login.headers["Set-Cookie"]
    assert set(login.json()) == {
        "access_token",
        "session_id",
        "token_type",
        "expires_in",
        "must_change_password",
    }
    assert login.json()["token_type"] == "Bearer"
    profile = expect(auth_http.request("GET", "/api/auth/me", access=access), 200)
    assert profile.json() == {
        "id": str(user),
        "email": email,
        "display_name": "Synthetic user",
        "role": "DOCTOR",
        "status": "ACTIVE",
        "must_change_password": False,
    }
    rotated = expect(
        auth_http.request("POST", "/api/auth/refresh", refresh=refresh, access=access),
        200,
    )
    _, replacement, rotated_session = credentials(rotated)
    assert rotated_session == session
    if refresh == replacement:
        raise AssertionError("Refresh token did not rotate")
    logged_out = expect(
        auth_http.request("POST", "/api/auth/logout", refresh=replacement), 204
    )
    assert all(
        attr in logged_out.headers["Set-Cookie"]
        for attr in ("Max-Age=0", "Secure", "HttpOnly", "Path=/api/auth")
    )
    secrets_absent((password, access, refresh), profile.text, logged_out.text)


def test_restricted_login_refresh_and_logout_on_production_routes(auth_http, auth_user):
    _, email, password = auth_user(temporary=True)
    login = expect(auth_http.login(email, password), 200)
    assert login.json()["must_change_password"] is True
    access, refresh, _ = credentials(login)
    expect(
        auth_http.request("GET", "/api/auth/me", access=access),
        403,
        "PASSWORD_CHANGE_REQUIRED",
    )
    rotated = expect(
        auth_http.request("POST", "/api/auth/refresh", refresh=refresh), 200
    )
    next_access, _, _ = credentials(rotated)
    assert rotated.json()["must_change_password"] is True
    expect(auth_http.request("POST", "/api/auth/logout", access=next_access), 204)


def test_login_audit_and_rate_limit_persist_without_credentials(
    auth_http, auth_user, auth_schema
):
    _, email, password = auth_user()
    for _ in range(5):
        expect(auth_http.login(email, password + "x"), 401, "INVALID_CREDENTIALS")
    expect(auth_http.login(email, password), 429, "LOGIN_RATE_LIMITED")
    with auth_schema.connect() as conn:
        rows = conn.execute(
            select(AuditLog.action, AuditLog.outcome, AuditLog.actor_user_id)
        ).all()
    assert rows.count(("LOGIN", "FAILURE", None)) == 5
    assert rows.count(("LOGIN_RATE_LIMITED", "DENIED", None)) == 1


def test_login_audit_failure_rolls_back_session_and_cookie(
    auth_http, auth_user, auth_schema, caplog
):
    _, email, password = auth_user()
    marker = token_hex(18)
    install_audit_failure(auth_schema, "LOGIN", marker)
    response = expect(auth_http.login(email, password), 503, "SERVICE_UNAVAILABLE")
    assert "Set-Cookie" not in response.headers
    with auth_schema.connect() as conn:
        for table in ("authentication_sessions", "refresh_tokens", "audit_logs"):
            assert conn.scalar(text(f"SELECT count(*) FROM {table}")) == 0
    secrets_absent((marker, password), response.text, caplog.text)


def test_login_rechecks_credential_after_verification(
    auth_http, auth_user, auth_schema, monkeypatch
):
    uid, email, password = auth_user()
    verified, release = Event(), Event()
    real = PasswordHash.verify
    replacement = PasswordHash.recommended().hash(f"A!{token_hex(16)}z")

    def pause(hasher, candidate, digest):
        accepted = real(hasher, candidate, digest)
        if accepted:
            verified.set()
            if not release.wait(5):
                raise RuntimeError("Credential recheck test timed out")
        return accepted

    monkeypatch.setattr(PasswordHash, "verify", pause)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(auth_http.login, email, password)
        try:
            assert verified.wait(4)
            with auth_schema.begin() as conn:
                conn.execute(
                    update(User).where(User.id == uid).values(password_hash=replacement)
                )
        finally:
            release.set()
        rejected = expect(pending.result(timeout=6), 401, "INVALID_CREDENTIALS")
        assert "Set-Cookie" not in rejected.headers
    with auth_schema.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM authentication_sessions")) == 0


def test_login_empty_existing_password_is_invalid_credentials(auth_http, auth_user):
    _, email, _ = auth_user()
    result = expect(auth_http.login(email, ""), 401, "INVALID_CREDENTIALS")
    assert "Set-Cookie" not in result.headers
