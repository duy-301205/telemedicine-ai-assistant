from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import text

from tests.auth_fixtures import credentials, expect, secrets_absent, simultaneous

pytest_plugins = ("tests.auth_fixtures",)


def test_a1_1_login_route_is_wired(auth_production_http):
    # This public request reaches HTTP without a migration or a seeded account.
    result = auth_production_http.login("fixture@example.com", "synthetic-only")
    assert result.status_code in {401, 503}
    assert result.headers.get("Cache-Control") == "no-store"


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://other.example"},
        {"X-CSRF-Protection": "0"},
    ],
    ids=["origin", "csrf"],
)
def test_a1_6_login_rejection_does_not_issue_session(
    auth_http, auth_user, auth_schema, headers
):
    _, email, password = auth_user()
    response = expect(
        auth_http.login(email, password, headers=headers), 403, "CSRF_REJECTED"
    )
    assert "Set-Cookie" not in response.headers
    with auth_schema.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM authentication_sessions")) == 0


def test_a1_1_normalized_login_refresh_and_me(auth_http, auth_user, auth_schema):
    _, email, password = auth_user()
    logged_in = expect(auth_http.login(f" {email.upper()} ", password), 200)
    access, cookie, session = credentials(logged_in)
    headers = logged_in.headers["Set-Cookie"].lower()
    for attribute in ("httponly", "samesite=strict", "path=/api/auth"):
        assert attribute in headers
    assert "domain=" not in headers
    assert 0 < logged_in.json()["expires_in"] <= 900
    with auth_schema.connect() as conn:
        digest = conn.scalar(text("SELECT token_digest FROM refresh_tokens"))
    assert digest == sha256(cookie.encode()).digest()
    secrets_absent((password, cookie), logged_in.text)
    renewed = expect(
        auth_http.request("POST", "/api/auth/refresh", refresh=cookie), 200
    )
    new_access, new_cookie, new_session = credentials(renewed)
    assert new_session == session
    if new_cookie == cookie:
        pytest.fail("Refresh did not rotate", pytrace=False)
    for token in (access, new_access):
        profile = expect(
            auth_http.request("GET", "/api/auth/me", access=token), 200
        ).json()
        assert (profile["email"], profile["display_name"], profile["role"]) == (
            email,
            "Synthetic user",
            "DOCTOR",
        )


def test_a1_2_invalid_credentials_are_indistinguishable(
    auth_http, auth_user, auth_schema
):
    _, active, password = auth_user()
    _, locked, locked_password = auth_user(status="LOCKED")
    results = [
        expect(
            auth_http.login("absent@example.com", password), 401, "INVALID_CREDENTIALS"
        ),
        expect(auth_http.login(locked, locked_password), 401, "INVALID_CREDENTIALS"),
        expect(auth_http.login(active, password + "x"), 401, "INVALID_CREDENTIALS"),
    ]
    assert len({r.json()["message"] for r in results}) == 1
    assert all("Set-Cookie" not in r.headers for r in results)
    with auth_schema.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM authentication_sessions")) == 0


@pytest.mark.parametrize("endpoint", ["access", "refresh"])
@pytest.mark.parametrize("deadline", ["idle", "absolute"])
@pytest.mark.parametrize("at_boundary", [False, True], ids=["before", "at"])
def test_a1_4_session_deadlines(
    auth_http, auth_user, auth_clock, deadline, endpoint, at_boundary
):
    _, email, password = auth_user()
    access, refresh, _ = credentials(expect(auth_http.login(email, password), 200))
    if deadline == "absolute":
        for _ in range(47):
            auth_clock.advance(timedelta(minutes=10))
            access, refresh, _ = credentials(
                expect(
                    auth_http.request("POST", "/api/auth/refresh", refresh=refresh), 200
                )
            )
            expect(
                auth_http.request(
                    "GET",
                    "/api/auth/me",
                    access=access,
                    headers={"X-User-Activity": "1"},
                ),
                200,
            )
        remaining = timedelta(minutes=10)
    else:
        auth_clock.advance(timedelta(minutes=20))
        access, refresh, _ = credentials(
            expect(auth_http.request("POST", "/api/auth/refresh", refresh=refresh), 200)
        )
        remaining = timedelta(minutes=10)
    auth_clock.advance(
        remaining if at_boundary else remaining - timedelta(milliseconds=1)
    )
    if endpoint == "access":
        result = auth_http.request("GET", "/api/auth/me", access=access)
    else:
        result = auth_http.request("POST", "/api/auth/refresh", refresh=refresh)
    expect(result, 401 if at_boundary else 200)


def test_a1_5_logout_revokes_only_current_session(auth_http, auth_user):
    _, email, password = auth_user()
    first, first_cookie, _ = credentials(expect(auth_http.login(email, password), 200))
    second, second_cookie, _ = credentials(
        expect(auth_http.login(email, password), 200)
    )
    for _ in range(2):
        response = expect(
            auth_http.request("POST", "/api/auth/logout", refresh=first_cookie), 204
        )
        assert "max-age=0" in response.headers["Set-Cookie"].lower()
    expect(auth_http.request("GET", "/api/auth/me", access=first), 401)
    expect(auth_http.request("POST", "/api/auth/refresh", refresh=first_cookie), 401)
    expect(auth_http.request("GET", "/api/auth/me", access=second), 200)
    expect(auth_http.request("POST", "/api/auth/refresh", refresh=second_cookie), 200)


@pytest.mark.parametrize("active", [False, True], ids=["automatic", "user-initiated"])
def test_a1_4_only_user_activity_extends_idle(auth_http, auth_user, auth_clock, active):
    _, email, password = auth_user()
    access, cookie, _ = credentials(expect(auth_http.login(email, password), 200))
    auth_clock.advance(timedelta(minutes=20))
    access, cookie, _ = credentials(
        expect(auth_http.request("POST", "/api/auth/refresh", refresh=cookie), 200)
    )
    expect(
        auth_http.request(
            "GET",
            "/api/auth/me",
            access=access,
            headers={"X-User-Activity": "1"} if active else {},
        ),
        200,
    )
    auth_clock.advance(timedelta(minutes=10))
    expect(
        auth_http.request("GET", "/api/auth/me", access=access), 200 if active else 401
    )


@pytest.mark.parametrize("mode", ["sequential", "concurrent"])
def test_refresh_reuse_revokes_only_matching_session(auth_http, auth_user, mode):
    _, email, password = auth_user()
    access, cookie, _ = credentials(expect(auth_http.login(email, password), 200))
    other, _, _ = credentials(expect(auth_http.login(email, password), 200))

    def refresh():
        return auth_http.request("POST", "/api/auth/refresh", refresh=cookie)

    responses = (
        simultaneous(refresh, refresh)
        if mode == "concurrent"
        else [refresh(), refresh()]
    )
    assert sorted(response.status_code for response in responses) == [200, 401]
    successor, successor_cookie, _ = credentials(
        next(r for r in responses if r.status_code == 200)
    )
    for rejected in (access, successor):
        expect(auth_http.request("GET", "/api/auth/me", access=rejected), 401)
    expect(
        auth_http.request("POST", "/api/auth/refresh", refresh=successor_cookie), 401
    )
    expect(auth_http.request("GET", "/api/auth/me", access=other), 200)


@pytest.mark.parametrize("operation", ["refresh", "logout"])
@pytest.mark.parametrize(
    "case", ["bad-origin", "bad-csrf", "invalid-uuid", "wrong-session"]
)
def test_a1_6_c1_rejection_preserves_session(auth_http, auth_user, operation, case):
    _, email, password = auth_user()
    access, cookie, _ = credentials(expect(auth_http.login(email, password), 200))
    headers, status, code = {
        "bad-origin": ({"Origin": "https://other.example"}, 403, None),
        "bad-csrf": ({"X-CSRF-Protection": "0"}, 403, None),
        "invalid-uuid": ({"X-Expected-Session": "invalid"}, 422, "VALIDATION_ERROR"),
        "wrong-session": (
            {"X-Expected-Session": str(uuid4())},
            409,
            "SESSION_CONTEXT_CHANGED",
        ),
    }[case]
    rejected = expect(
        auth_http.request(
            "POST", f"/api/auth/{operation}", refresh=cookie, headers=headers
        ),
        status,
        code,
    )
    assert "Set-Cookie" not in rejected.headers
    expect(auth_http.request("GET", "/api/auth/me", access=access), 200)
    expect(auth_http.request("POST", "/api/auth/refresh", refresh=cookie), 200)
