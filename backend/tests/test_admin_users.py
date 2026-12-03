from secrets import token_hex

import pytest
from sqlalchemy import text

from tests.auth_fixtures import (
    actor_commit_order,
    credentials,
    expect,
    secrets_absent,
    simultaneous,
)

pytest_plugins = ("tests.auth_fixtures",)
USERS = "/api/admin/users"


@pytest.fixture
def administrator(auth_http, auth_user):
    user_id, email, password = auth_user("ADMIN")
    access, _, _ = credentials(expect(auth_http.login(email, password), 200))
    return user_id, access


def user_payload(email, **overrides):
    return {
        "email": email,
        "display_name": "Synthetic profile",
        "role": "STAFF",
        "temporary_password": f"A!{token_hex(12)}z",
        **overrides,
    }


def test_a2_2_admin_create_list_read_update(auth_http, administrator):
    _, access = administrator
    payload = user_payload(" Mixed@Example.com ")
    created = expect(auth_http.request("POST", USERS, access=access, json=payload), 201)
    profile = created.json()
    assert profile["email"] == "mixed@example.com"
    assert profile["status"] == "ACTIVE" and profile["role"] == "STAFF"
    assert profile["must_change_password"] is True
    path = f"{USERS}/{profile['id']}"
    detail = expect(auth_http.request("GET", path, access=access), 200)
    page = expect(
        auth_http.request(
            "GET", USERS, access=access, params={"page": 1, "page_size": 100}
        ),
        200,
    )
    updated = expect(
        auth_http.request(
            "PATCH", path, access=access, json={"display_name": "Renamed"}
        ),
        200,
    )
    assert detail.json() == profile
    assert profile in page.json()["items"]
    assert updated.json()["display_name"] == "Renamed"
    secrets_absent(
        (payload["temporary_password"], "password_hash", "access_token"),
        *(r.text for r in (created, detail, page, updated)),
    )


@pytest.mark.parametrize("attempt", range(10))
def test_a2_3_concurrent_duplicate_normalized_email(auth_http, administrator, attempt):
    _, access = administrator
    email = f"collision-{attempt}@example.com"
    responses = simultaneous(
        lambda: auth_http.request(
            "POST", USERS, access=access, json=user_payload(email)
        ),
        lambda: auth_http.request(
            "POST", USERS, access=access, json=user_payload(f" {email.upper()} ")
        ),
    )
    assert sorted(r.status_code for r in responses) == [201, 409]
    expect(
        next(r for r in responses if r.status_code == 409), 409, "EMAIL_ALREADY_EXISTS"
    )
    page = expect(auth_http.request("GET", USERS, access=access), 200).json()
    assert sum(user["email"] == email for user in page["items"]) == 1


@pytest.mark.parametrize("variant", ["exact", "normalized"])
def test_a2_3_duplicate_locked_account(auth_http, auth_user, administrator, variant):
    _, access = administrator
    _, email, _ = auth_user(status="LOCKED")
    candidate = email if variant == "exact" else f" {email.upper()} "
    expect(
        auth_http.request("POST", USERS, access=access, json=user_payload(candidate)),
        409,
        "EMAIL_ALREADY_EXISTS",
    )


@pytest.mark.parametrize("operation", ["lock", "role"])
def test_a2_4_a2_5_revoke_all_old_sessions(
    auth_http, auth_user, administrator, operation
):
    _, access = administrator
    target, email, password = auth_user()
    old = [credentials(expect(auth_http.login(email, password), 200)) for _ in range(2)]
    path = f"{USERS}/{target}"
    if operation == "lock":
        expect(auth_http.request("POST", f"{path}/lock", access=access), 200)
        expect(auth_http.login(email, password), 401, "INVALID_CREDENTIALS")
        for token, cookie, _ in old:
            expect(auth_http.request("GET", "/api/auth/me", access=token), 401)
            expect(auth_http.request("POST", "/api/auth/refresh", refresh=cookie), 401)
        expect(auth_http.request("POST", f"{path}/unlock", access=access), 200)
    else:
        expect(
            auth_http.request("PATCH", path, access=access, json={"role": "STAFF"}), 200
        )
    for token, cookie, _ in old:
        expect(auth_http.request("GET", "/api/auth/me", access=token), 401)
        expect(auth_http.request("POST", "/api/auth/refresh", refresh=cookie), 401)
    new, _, _ = credentials(expect(auth_http.login(email, password), 200))
    assert expect(auth_http.request("GET", "/api/auth/me", access=new), 200).json()[
        "role"
    ] == ("STAFF" if operation == "role" else "DOCTOR")


@pytest.mark.parametrize(
    "method,suffix,payload",
    [
        ("POST", "/lock", None),
        ("PATCH", "", {"role": "STAFF"}),
    ],
)
def test_a2_6_last_admin_is_protected(
    auth_http, administrator, method, suffix, payload
):
    actor, access = administrator
    kwargs = {"json": payload} if payload is not None else {}
    expect(
        auth_http.request(method, f"{USERS}/{actor}{suffix}", access=access, **kwargs),
        409,
        "LAST_ACTIVE_ADMIN",
    )


@pytest.mark.parametrize("attempt", range(10))
def test_a2_6_competing_admin_lock_and_demotion(
    auth_http, auth_user, administrator, auth_schema, attempt
):
    first, access = administrator
    second, email, password = auth_user("ADMIN")
    other, _, _ = credentials(expect(auth_http.login(email, password), 200))
    responses = simultaneous(
        lambda: auth_http.request("POST", f"{USERS}/{first}/lock", access=access),
        lambda: auth_http.request(
            "PATCH", f"{USERS}/{second}", access=other, json={"role": "STAFF"}
        ),
    )
    assert sorted(r.status_code for r in responses) == [200, 409]
    with auth_schema.connect() as conn:
        assert (
            conn.scalar(
                text(
                    "SELECT count(*) FROM users WHERE role='ADMIN' AND status='ACTIVE'"
                )
            )
            == 1
        )


@pytest.mark.parametrize("email", [" ", "malformed", "Display <valid@example.com>"])
def test_a2_7_invalid_email_has_no_side_effect(
    auth_http, administrator, auth_schema, email
):
    _, access = administrator
    expect(
        auth_http.request("POST", USERS, access=access, json=user_payload(email)),
        422,
        "VALIDATION_ERROR",
    )
    with auth_schema.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM users")) == 1


def test_a2_7_email_is_immutable_and_hard_delete_is_absent(
    auth_http, auth_user, administrator
):
    _, access = administrator
    target, email, _ = auth_user()
    path = f"{USERS}/{target}"
    expect(
        auth_http.request(
            "PATCH", path, access=access, json={"email": "new@example.com"}
        ),
        422,
        "VALIDATION_ERROR",
    )
    assert auth_http.request("DELETE", path, access=access).status_code in {404, 405}
    assert (
        expect(auth_http.request("GET", path, access=access), 200).json()["email"]
        == email
    )


@pytest.mark.parametrize(
    "actor_first", [True, False], ids=["revoke-first", "write-first"]
)
@pytest.mark.parametrize(
    "operation,action",
    [
        ("create", "USER_CREATED"),
        ("update", "USER_UPDATED"),
        ("role", "ROLE_CHANGED"),
        ("lock", "USER_LOCKED"),
        ("unlock", "USER_UNLOCKED"),
    ],
)
def test_s2_admin_mutation_rechecks_actor_under_lock(
    auth_http,
    auth_user,
    administrator,
    auth_schema,
    actor_first,
    operation,
    action,
):
    actor, access = administrator
    auth_user("ADMIN")
    target, _, _ = auth_user(status="LOCKED" if operation == "unlock" else "ACTIVE")
    path = f"{USERS}/{target}"
    method, url, payload, success = {
        "create": ("POST", USERS, user_payload("new@example.com"), 201),
        "update": ("PATCH", path, {"display_name": "Changed"}, 200),
        "role": ("PATCH", path, {"role": "STAFF"}, 200),
        "lock": ("POST", f"{path}/lock", None, 200),
        "unlock": ("POST", f"{path}/unlock", None, 200),
    }[operation]

    def mutate():
        return auth_http.request(
            method,
            url,
            access=access,
            **({"json": payload} if payload is not None else {}),
        )

    response = actor_commit_order(
        auth_schema,
        actor,
        mutate,
        actor_first=actor_first,
        revoke_sql="UPDATE users SET role='STAFF' WHERE id=:actor",
    )
    expect(response, 403 if actor_first else success)
    with auth_schema.connect() as conn:
        count = conn.scalar(
            text(
                "SELECT count(*) FROM audit_logs WHERE action=:a AND outcome='SUCCESS'"
            ),
            {"a": action},
        )
        assert count == (0 if actor_first else 1)
        assert (
            conn.scalar(
                text(
                    "SELECT count(*) FROM users WHERE role='ADMIN' AND status='ACTIVE'"
                )
            )
            == 1
        )
