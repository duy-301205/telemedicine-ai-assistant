from secrets import token_hex

import pytest
from sqlalchemy import text

from tests.auth_fixtures import credentials, expect, simultaneous
from tests.test_admin_users import USERS

pytest_plugins = ("tests.auth_fixtures",)


@pytest.fixture
def administrator(auth_http, auth_user):
    _user_id, email, password = auth_user("ADMIN")
    return credentials(expect(auth_http.login(email, password), 200))[0]


@pytest.mark.parametrize("attempt", range(3))
def test_competing_refresh_reuse_leaves_no_live_successor(
    auth_http, auth_user, auth_schema, attempt
):
    _user_id, email, password = auth_user()
    access, refresh, session_id = credentials(
        expect(auth_http.login(email, password), 200)
    )

    responses = simultaneous(
        lambda: auth_http.request("POST", "/api/auth/refresh", refresh=refresh),
        lambda: auth_http.request("POST", "/api/auth/refresh", refresh=refresh),
    )

    assert sorted(response.status_code for response in responses) == [200, 401]
    successor = next(response for response in responses if response.status_code == 200)
    next_access, next_refresh, next_session = credentials(successor)
    assert next_session == session_id
    with auth_schema.connect() as connection:
        revoked_at = connection.scalar(
            text("SELECT revoked_at FROM authentication_sessions WHERE id=:id"),
            {"id": session_id},
        )
        live_tokens = connection.scalar(
            text(
                "SELECT count(*) FROM refresh_tokens "
                "WHERE session_id=:id AND consumed_at IS NULL"
            ),
            {"id": session_id},
        )
    assert revoked_at is not None
    assert live_tokens == 1
    expect(auth_http.request("GET", "/api/auth/me", access=access), 401)
    expect(auth_http.request("GET", "/api/auth/me", access=next_access), 401)
    expect(auth_http.request("POST", "/api/auth/refresh", refresh=next_refresh), 401)


@pytest.mark.parametrize("mutation", ["role", "lock", "reset"])
def test_refresh_races_with_account_session_revocation(
    auth_http, auth_user, auth_schema, administrator, mutation
):
    admin_access = administrator
    target, email, password = auth_user("STAFF")
    original = credentials(expect(auth_http.login(email, password), 200))
    access, refresh, session_id = original
    temporary_password = f"A!{token_hex(12)}z"

    def mutate_account():
        if mutation == "role":
            return auth_http.request(
                "PATCH",
                f"{USERS}/{target}",
                access=admin_access,
                json={"role": "DOCTOR"},
            )
        if mutation == "lock":
            return auth_http.request(
                "POST", f"{USERS}/{target}/lock", access=admin_access
            )
        return auth_http.request(
            "POST",
            f"{USERS}/{target}/reset-password",
            access=admin_access,
            json={"temporary_password": temporary_password},
        )

    refresh_response, mutation_response = simultaneous(
        lambda: auth_http.request("POST", "/api/auth/refresh", refresh=refresh),
        mutate_account,
    )

    assert refresh_response.status_code in {200, 401}
    assert mutation_response.status_code == (204 if mutation == "reset" else 200)
    with auth_schema.connect() as connection:
        revoked_at = connection.scalar(
            text("SELECT revoked_at FROM authentication_sessions WHERE id=:id"),
            {"id": session_id},
        )
        row = connection.execute(
            text("SELECT role, status FROM users WHERE id=:id"), {"id": target}
        ).one()
    assert revoked_at is not None
    if mutation == "role":
        assert row == ("DOCTOR", "ACTIVE")
    elif mutation == "lock":
        assert row == ("STAFF", "LOCKED")
    else:
        assert row == ("STAFF", "ACTIVE")

    expect(auth_http.request("GET", "/api/auth/me", access=access), 401)
    if refresh_response.status_code == 200:
        next_access, next_refresh, next_session = credentials(refresh_response)
        assert next_session == session_id
        expect(auth_http.request("GET", "/api/auth/me", access=next_access), 401)
        expect(
            auth_http.request("POST", "/api/auth/refresh", refresh=next_refresh),
            401,
        )
    if mutation == "reset":
        assert "temporary_password" not in mutation_response.text
        expect(auth_http.login(email, temporary_password), 200)
