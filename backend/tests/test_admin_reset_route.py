from secrets import token_hex

from tests.auth_fixtures import credentials, expect, secrets_absent

pytest_plugins = ("tests.auth_fixtures",)


def test_admin_self_reset_returns_204_and_revokes_both_sessions(auth_http, auth_user):
    actor, email, password = auth_user("ADMIN")
    old = [credentials(expect(auth_http.login(email, password), 200)) for _ in range(2)]
    temporary = f"A!{token_hex(12)}z"
    result = expect(
        auth_http.request(
            "POST",
            f"/api/admin/users/{actor}/reset-password",
            access=old[0][0],
            json={"temporary_password": temporary},
        ),
        204,
    )
    assert result.content == b""
    assert "Set-Cookie" not in result.headers
    for access, refresh, _ in old:
        expect(auth_http.request("GET", "/api/auth/me", access=access), 401)
        expect(auth_http.request("POST", "/api/auth/refresh", refresh=refresh), 401)
    grant = expect(auth_http.login(email, temporary), 200)
    assert grant.json()["must_change_password"] is True
    expect(
        auth_http.request("GET", "/api/admin/users", access=credentials(grant)[0]),
        403,
        "PASSWORD_CHANGE_REQUIRED",
    )
    secrets_absent((temporary, password), result.text)


def test_reset_preserves_locked_state_until_admin_unlocks(auth_http, auth_user):
    _, email, password = auth_user("ADMIN")
    admin = credentials(expect(auth_http.login(email, password), 200))[0]
    target, locked_email, _ = auth_user("STAFF", status="LOCKED")
    new = f"A!{token_hex(12)}z"
    path = f"/api/admin/users/{target}"
    expect(
        auth_http.request(
            "POST",
            f"{path}/reset-password",
            access=admin,
            json={"temporary_password": new},
        ),
        204,
    )
    locked = expect(auth_http.request("GET", path, access=admin), 200).json()
    assert locked["status"] == "LOCKED" and locked["must_change_password"] is True
    expect(auth_http.login(locked_email, new), 401, "INVALID_CREDENTIALS")
    unlocked = expect(
        auth_http.request("POST", f"{path}/unlock", access=admin), 200
    ).json()
    assert unlocked["status"] == "ACTIVE" and unlocked["must_change_password"] is True
    assert (
        expect(auth_http.login(locked_email, new), 200).json()["must_change_password"]
        is True
    )
