from datetime import timedelta
from secrets import token_urlsafe
from uuid import uuid4

import pytest
from fastapi import Request, Response
from sqlalchemy import select, text
from starlette.responses import JSONResponse

from app.core.auth_http import auth_error
from app.db.auth_models import AuthenticationSession, User
from app.modules.audit.service import AuditWriteError
from app.modules.authentication.access_tokens import (
    AccessTokenError,
    verify_access_token,
)
from app.modules.authentication.credentials import normalize_email, verify_password
from app.modules.authentication.refresh_tokens import new_refresh_secret, refresh_digest
from app.modules.authentication.sessions import (
    SessionError,
    SessionService,
    revoke_user_sessions,
    session_is_live,
)
from tests import test_auth_audit as audit_cases
from tests import test_authentication as session_cases
from tests.auth_fixtures import credentials, expect

pytest_plugins = ("tests.auth_fixtures",)
test_a1_1_normalized_login_refresh_and_me = (
    session_cases.test_a1_1_normalized_login_refresh_and_me
)
test_a1_4_session_deadlines = session_cases.test_a1_4_session_deadlines
test_a1_4_only_user_activity_extends_idle = (
    session_cases.test_a1_4_only_user_activity_extends_idle
)
test_a1_5_logout_revokes_only_current_session = (
    session_cases.test_a1_5_logout_revokes_only_current_session
)
test_refresh_reuse_revokes_only_matching_session = (
    session_cases.test_refresh_reuse_revokes_only_matching_session
)
test_a1_6_c1_rejection_preserves_session = (
    session_cases.test_a1_6_c1_rejection_preserves_session
)
test_s1_audit_savepoint_failure_still_commits_and_blocks_refresh = (
    audit_cases.test_s1_audit_savepoint_failure_still_commits_and_blocks_refresh
)
test_s1_uncertain_revocation_does_not_change_cookie = (
    audit_cases.test_s1_uncertain_revocation_does_not_change_cookie
)


@pytest.fixture
def sessions(auth_schema, auth_config, auth_clock):
    return SessionService(auth_schema, auth_config, clock=lambda _: auth_clock())


@pytest.fixture
def auth_http(auth_http_unseeded, auth_schema, auth_config, auth_clock, sessions):
    """Test-only bridge for the existing HTTP assertions before T017/T018."""
    app = auth_http_unseeded.app

    def identity(request):
        value = request.headers.get("authorization", "").removeprefix("Bearer ")
        try:
            return verify_access_token(auth_config, value, now=auth_clock())
        except AccessTokenError:
            return None

    def response(grant):
        result = JSONResponse(
            {
                "access_token": grant.access.access_token,
                "token_type": "Bearer",
                "expires_in": grant.access.expires_in,
                "session_id": str(grant.session_id),
                "must_change_password": grant.must_change_password,
            }
        )
        result.set_cookie(
            "refresh_token",
            grant.refresh_token,
            path="/api/auth",
            httponly=True,
            samesite="strict",
            secure=auth_config.cookie_secure,
        )
        return result

    def clear_cookie(result):
        result.delete_cookie(
            "refresh_token",
            path="/api/auth",
            httponly=True,
            samesite="strict",
            secure=auth_config.cookie_secure,
        )
        return result

    @app.post("/api/auth/login")
    def login(body: dict):
        with auth_schema.begin() as conn:
            user = (
                conn.execute(
                    select(User.__table__).where(
                        User.email == normalize_email(body["email"]),
                    )
                )
                .mappings()
                .one()
            )
            if not verify_password(body["password"], user.password_hash).valid:
                return auth_error("INVALID_CREDENTIALS")
            grant = sessions.open_session(
                conn, user_id=user.id, verified_password_hash=user.password_hash
            )
        return response(grant)

    @app.get("/api/auth/me")
    def me(request: Request):
        principal = identity(request)
        if principal is None:
            return auth_error("AUTHENTICATION_REQUIRED")
        with auth_schema.begin() as conn:
            user = (
                conn.execute(select(User.__table__).where(User.id == principal.user_id))
                .mappings()
                .one()
            )
            session = (
                conn.execute(
                    select(AuthenticationSession.__table__).where(
                        AuthenticationSession.id == principal.session_id,
                    )
                )
                .mappings()
                .one()
            )
            if not session_is_live(session, auth_clock()):
                return auth_error("AUTHENTICATION_REQUIRED")
            if request.headers.get("X-User-Activity") == "1":
                sessions.record_user_activity(conn, principal)
            return {key: user[key] for key in ("email", "display_name", "role")}

    @app.post("/api/auth/refresh")
    def refresh(request: Request):
        try:
            grant = sessions.refresh(
                request.cookies.get("refresh_token"),
                expected_session=request.state.expected_session,
            )
        except SessionError as error:
            result = auth_error(error.code)
            return (
                clear_cookie(result) if error.code == "SESSION_UNAVAILABLE" else result
            )
        return response(grant)

    @app.post("/api/auth/logout")
    def logout(request: Request):
        try:
            sessions.logout(
                request.cookies.get("refresh_token"),
                bearer=identity(request),
                expected_session=request.state.expected_session,
            )
        except SessionError as error:
            return auth_error(error.code)
        return clear_cookie(Response(status_code=204))

    return auth_http_unseeded


def test_opaque_refresh_is_canonical_and_never_echoed():
    first, second = new_refresh_secret(), new_refresh_secret()
    assert refresh_digest(first.value) == first.digest and len(first.digest) == 32
    assert first.digest != second.digest
    assert refresh_digest(first.value + "=") is None
    assert refresh_digest(first.value[:-1] + "-") is None
    assert first.value not in repr(first)


def test_unrecognized_refresh_does_not_revoke_session(auth_http, auth_user, sessions):
    _, email, password = auth_user()
    access, refresh, _ = credentials(expect(auth_http.login(email, password), 200))
    with pytest.raises(SessionError, match="^SESSION_UNAVAILABLE$"):
        sessions.refresh(token_urlsafe(32))
    expect(auth_http.request("GET", "/api/auth/me", access=access), 200)
    assert sessions.refresh(refresh).absolute_expires_at is not None


def test_logout_compares_all_verified_credentials_before_revocation(
    auth_http, auth_user
):
    _, email, password = auth_user()
    first, _, _ = credentials(expect(auth_http.login(email, password), 200))
    second, cookie, _ = credentials(expect(auth_http.login(email, password), 200))
    result = expect(
        auth_http.request("POST", "/api/auth/logout", access=first, refresh=cookie),
        409,
        "SESSION_CONTEXT_CHANGED",
    )
    assert "Set-Cookie" not in result.headers
    for access in (first, second):
        expect(auth_http.request("GET", "/api/auth/me", access=access), 200)
    expect(auth_http.request("POST", "/api/auth/logout", access=first), 204)
    expect(auth_http.request("GET", "/api/auth/me", access=first), 401)
    expect(auth_http.request("GET", "/api/auth/me", access=second), 200)


def test_bulk_revocation_rolls_back_with_user_transaction(
    auth_http, auth_user, auth_schema, auth_clock
):
    user, email, password = auth_user()
    other, other_email, other_password = auth_user()
    target = [
        credentials(expect(auth_http.login(email, password), 200)) for _ in range(2)
    ]
    other_access, _, _ = credentials(
        expect(auth_http.login(other_email, other_password), 200)
    )
    with auth_schema.connect() as conn:
        with conn.begin() as transaction:
            assert (
                revoke_user_sessions(
                    conn, user, reason="PASSWORD_CHANGED", clock=lambda _: auth_clock()
                )
                == 2
            )
            transaction.rollback()
    for access, _, _ in target:
        expect(auth_http.request("GET", "/api/auth/me", access=access), 200)
    with auth_schema.begin() as conn:
        assert (
            revoke_user_sessions(
                conn, user, reason="PASSWORD_CHANGED", clock=lambda _: auth_clock()
            )
            == 2
        )
        assert (
            revoke_user_sessions(
                conn, user, reason="PASSWORD_CHANGED", clock=lambda _: auth_clock()
            )
            == 0
        )
        assert (
            conn.scalar(
                text(
                    "SELECT count(*) FROM authentication_sessions WHERE user_id=:id AND revoked_at IS NOT NULL"
                ),
                {"id": other},
            )
            == 0
        )
    for access, token, _ in target:
        expect(auth_http.request("GET", "/api/auth/me", access=access), 401)
        expect(auth_http.request("POST", "/api/auth/refresh", refresh=token), 401)
    expect(auth_http.request("GET", "/api/auth/me", access=other_access), 200)


def test_open_rechecks_verified_hash_and_rolls_back_if_audit_fails(
    auth_schema, auth_user, sessions
):
    user, _, _ = auth_user()
    with auth_schema.begin() as conn:
        with pytest.raises(SessionError, match="^INVALID_CREDENTIALS$"):
            sessions.open_session(conn, user_id=user, verified_password_hash="obsolete")
        stored = conn.scalar(select(User.password_hash).where(User.id == user))
        conn.execute(text("ALTER TABLE audit_logs ADD CHECK (action <> 'LOGIN')"))
    with pytest.raises(AuditWriteError), auth_schema.begin() as conn:
        sessions.open_session(conn, user_id=user, verified_password_hash=stored)
    with auth_schema.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM authentication_sessions")) == 0
        assert conn.scalar(text("SELECT count(*) FROM refresh_tokens")) == 0


def test_refresh_denies_context_before_consuming_or_revoking(
    auth_http, auth_user, sessions, auth_clock
):
    _, email, password = auth_user()
    initial = expect(auth_http.login(email, password), 200)
    _, token, _ = credentials(initial)
    rotated = sessions.refresh(token)
    with pytest.raises(SessionError, match="^SESSION_CONTEXT_CHANGED$"):
        sessions.refresh(token, expected_session=uuid4())
    auth_clock.advance(timedelta(minutes=1))
    assert sessions.refresh(rotated.refresh_token).session_id == rotated.session_id
