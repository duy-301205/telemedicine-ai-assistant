from secrets import token_hex

import pytest
from sqlalchemy import text

from tests.auth_fixtures import actor_commit_order, credentials, expect, simultaneous

pytest_plugins = ("tests.auth_fixtures",)
CHANGE = "/api/auth/change-password"


def change(http, access, current, new):
    return http.request(
        "POST",
        CHANGE,
        access=access,
        json={"current_password": current, "new_password": new},
    )


def reset(http, access, target, new):
    return http.request(
        "POST",
        f"/api/admin/users/{target}/reset-password",
        access=access,
        json={"temporary_password": new},
    )


def assert_revoked(http, sessions):
    for token, cookie, _ in sessions:
        expect(http.request("GET", "/api/auth/me", access=token), 401)
        expect(http.request("POST", "/api/auth/refresh", refresh=cookie), 401)


@pytest.mark.parametrize("operation", ["change", "reset"])
def test_a4_1_a4_4_password_mutation_revokes_two_sessions(
    auth_http, auth_user, operation
):
    target, email, old = auth_user()
    sessions = [credentials(expect(auth_http.login(email, old), 200)) for _ in range(2)]
    new = f"A!{token_hex(12)}z"
    if operation == "reset":
        _, admin_email, admin_password = auth_user("ADMIN")
        admin, _, _ = credentials(
            expect(auth_http.login(admin_email, admin_password), 200)
        )
        expect(reset(auth_http, admin, target, new), 204)
    else:
        expect(change(auth_http, sessions[0][0], old, new), 204)
    assert_revoked(auth_http, sessions)
    expect(auth_http.login(email, old), 401)
    result = expect(auth_http.login(email, new), 200)
    assert result.json()["must_change_password"] is (operation == "reset")


def test_a4_2_wrong_current_password_keeps_credential_and_session(auth_http, auth_user):
    _, email, password = auth_user()
    access, cookie, _ = credentials(expect(auth_http.login(email, password), 200))
    expect(
        change(auth_http, access, password + "x", f"A!{token_hex(12)}z"),
        400,
        "CURRENT_PASSWORD_INVALID",
    )
    expect(auth_http.request("GET", "/api/auth/me", access=access), 200)
    expect(auth_http.request("POST", "/api/auth/refresh", refresh=cookie), 200)
    expect(auth_http.login(email, password), 200)


@pytest.mark.parametrize("role", ["ADMIN", "STAFF"])
def test_a4_3_temporary_session_has_only_three_allowed_operations(
    auth_http, auth_user, role
):
    _, email, temporary = auth_user(role, temporary=True)
    access, cookie, session = credentials(
        expect(auth_http.login(email, temporary), 200)
    )
    expect(
        auth_http.request("GET", "/api/auth/me", access=access),
        403,
        "PASSWORD_CHANGE_REQUIRED",
    )
    expect(auth_http.request("GET", "/api/admin/users", access=access), 403)
    refresh = expect(
        auth_http.request("POST", "/api/auth/refresh", refresh=cookie), 200
    )
    assert refresh.json()["must_change_password"] is True
    access, cookie, same_session = credentials(refresh)
    assert session == same_session
    other, other_cookie, other_session = credentials(
        expect(auth_http.login(email, temporary), 200)
    )
    expect(auth_http.request("POST", "/api/auth/logout", refresh=other_cookie), 204)
    new = f"A!{token_hex(12)}z"
    expect(change(auth_http, access, temporary, new), 204)
    assert_revoked(
        auth_http, [(access, cookie, session), (other, other_cookie, other_session)]
    )
    active, _, _ = credentials(expect(auth_http.login(email, new), 200))
    expect(auth_http.request("GET", "/api/auth/me", access=active), 200)
    expect(
        auth_http.request("GET", "/api/admin/users", access=active),
        200 if role == "ADMIN" else 403,
    )


@pytest.mark.parametrize("operation", ["create", "reset", "change"])
@pytest.mark.parametrize("case", ["7", "8", "128", "129", "weak", "whitespace"])
def test_a4_5_password_policy_on_all_three_flows(auth_http, auth_user, operation, case):
    _, admin_email, admin_password = auth_user("ADMIN")
    admin, _, _ = credentials(expect(auth_http.login(admin_email, admin_password), 200))
    target, email, old = auth_user()
    access, _, _ = credentials(expect(auth_http.login(email, old), 200))
    long_password = token_hex(64)
    candidate = {
        "7": "Å7!z界Qx",
        "8": "Å7!z界Qx2",
        "128": long_password,
        "129": long_password + "x",
        "weak": "password",
        "whitespace": f"  A!{token_hex(12)}z  ",
    }[case]
    if operation == "create":
        email = "created@example.com"
        result = auth_http.request(
            "POST",
            "/api/admin/users",
            access=admin,
            json={
                "email": email,
                "display_name": "Synthetic",
                "role": "STAFF",
                "temporary_password": candidate,
            },
        )
    elif operation == "reset":
        result = reset(auth_http, admin, target, candidate)
    else:
        result = change(auth_http, access, old, candidate)
    if case in {"7", "129", "weak"}:
        expect(result, 422, "PASSWORD_WEAK" if case == "weak" else "VALIDATION_ERROR")
        expect(auth_http.request("GET", "/api/auth/me", access=access), 200)
        if case == "129":
            expect(auth_http.login(email, candidate), 422, "VALIDATION_ERROR")
        else:
            expect(auth_http.login(email, candidate), 401, "INVALID_CREDENTIALS")
        if operation != "create":
            expect(auth_http.login(email, old), 200)
        return
    expect(result, 201 if operation == "create" else 204)
    expect(auth_http.login(email, candidate), 200)
    if case == "whitespace":
        expect(auth_http.login(email, candidate.strip()), 401)
    if case == "128":
        expect(auth_http.login(email, candidate[:-1] + "x"), 401)


@pytest.mark.parametrize("competition", ["two-changes", "change-reset", "two-resets"])
def test_a4_6_competing_password_writes(auth_http, auth_user, competition):
    target, email, old = auth_user()
    _, admin_email, admin_password = auth_user("ADMIN")
    admin, _, _ = credentials(expect(auth_http.login(admin_email, admin_password), 200))
    sessions = [credentials(expect(auth_http.login(email, old), 200)) for _ in range(2)]
    first, second = [f"A!{token_hex(12)}z" for _ in range(2)]
    if competition == "two-changes":
        responses = simultaneous(
            lambda: change(auth_http, sessions[0][0], old, first),
            lambda: change(auth_http, sessions[1][0], old, second),
        )
        assert sorted(r.status_code for r in responses) == [204, 401]
    elif competition == "change-reset":
        changed, reset_result = simultaneous(
            lambda: change(auth_http, sessions[0][0], old, first),
            lambda: reset(auth_http, admin, target, second),
        )
        assert changed.status_code in {204, 401}
        expect(reset_result, 204)
    else:
        responses = simultaneous(
            lambda: reset(auth_http, admin, target, first),
            lambda: reset(auth_http, admin, target, second),
        )
        assert [r.status_code for r in responses] == [204, 204]
    assert_revoked(auth_http, sessions)
    expect(auth_http.login(email, old), 401)
    outcomes = [auth_http.login(email, value).status_code for value in (first, second)]
    assert sorted(outcomes) == [200, 401]
    if competition == "change-reset":
        assert outcomes == [401, 200]
    if competition == "two-changes":
        assert outcomes[0] == (200 if responses[0].status_code == 204 else 401)


@pytest.mark.parametrize("operation", ["reset", "change"])
@pytest.mark.parametrize(
    "actor_first", [True, False], ids=["revoke-first", "write-first"]
)
def test_s2_password_write_and_actor_revocation(
    auth_http,
    auth_user,
    auth_schema,
    operation,
    actor_first,
):
    actor, email, old = auth_user("ADMIN" if operation == "reset" else "STAFF")
    access, _, _ = credentials(expect(auth_http.login(email, old), 200))
    new = f"A!{token_hex(12)}z"
    if operation == "reset":
        auth_user("ADMIN")
        target, target_email, _ = auth_user()
        sql = "UPDATE users SET role='STAFF' WHERE id=:actor"
    else:
        target, target_email = actor, email
        sql = (
            "UPDATE authentication_sessions SET revoked_at=created_at, "
            "revocation_reason='LOGOUT' WHERE user_id=:actor"
        )

    def mutate():
        if operation == "reset":
            return reset(auth_http, access, target, new)
        return change(auth_http, access, old, new)

    response = actor_commit_order(
        auth_schema, actor, mutate, actor_first=actor_first, revoke_sql=sql
    )
    expect(response, (403 if operation == "reset" else 401) if actor_first else 204)
    expect(auth_http.login(target_email, new), 401 if actor_first else 200)
    action = "PASSWORD_RESET" if operation == "reset" else "PASSWORD_CHANGED"
    with auth_schema.connect() as conn:
        successes = conn.scalar(
            text(
                "SELECT count(*) FROM audit_logs WHERE action=:action AND outcome='SUCCESS'"
            ),
            {"action": action},
        )
    assert successes == (0 if actor_first else 1)
