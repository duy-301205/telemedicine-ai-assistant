from datetime import timedelta
from secrets import token_hex

import pytest
from sqlalchemy import text

from tests.auth_fixtures import credentials, expect

pytest_plugins = ("tests.auth_fixtures",)

ADMIN_CASES = [
    ("GET", "/api/admin/users", None, 200),
    ("POST", "/api/admin/users", "create", 201),
    ("GET", "/api/admin/users/{target}", None, 200),
    ("PATCH", "/api/admin/users/{target}", "update", 200),
    ("POST", "/api/admin/users/{target}/lock", None, 200),
    ("POST", "/api/admin/users/{target}/unlock", None, 200),
    ("POST", "/api/admin/users/{target}/reset-password", "reset", 204),
    ("GET", "/api/admin/audit-logs", None, 200),
]


def admin_request(http, method, path, action, target, access):
    new = f"A!{token_hex(12)}z"
    payloads = {
        "create": {
            "email": "candidate@example.com",
            "display_name": "Candidate",
            "role": "ADMIN",
            "temporary_password": new,
        },
        "update": {"display_name": "Altered"},
        "reset": {"temporary_password": new},
    }
    return http.request(
        method,
        path.format(target=target),
        access=access,
        **({"json": payloads[action]} if action else {}),
    )


@pytest.mark.parametrize(
    "role", ["ADMIN", "DOCTOR", "STAFF", "anonymous", "expired", "revoked", "limited"]
)
@pytest.mark.parametrize("method,path,action,success", ADMIN_CASES)
def test_a3_admin_operation_matrix(
    auth_http,
    auth_user,
    auth_clock,
    auth_schema,
    role,
    method,
    path,
    action,
    success,
):
    target, _, _ = auth_user(status="LOCKED" if path.endswith("/unlock") else "ACTIVE")
    access = None
    if role != "anonymous":
        _, email, password = auth_user(
            role if role in {"ADMIN", "DOCTOR", "STAFF"} else "ADMIN",
            temporary=role == "limited",
        )
        access, cookie, _ = credentials(expect(auth_http.login(email, password), 200))
        if role == "expired":
            auth_clock.advance(timedelta(minutes=30))
        elif role == "revoked":
            expect(auth_http.request("POST", "/api/auth/logout", refresh=cookie), 204)
    status = (
        success
        if role == "ADMIN"
        else 403
        if role in {"DOCTOR", "STAFF", "limited"}
        else 401
    )
    query = text(
        "SELECT id, email, display_name, role, status, password_hash, must_change_password "
        "FROM users ORDER BY id"
    )
    with auth_schema.connect() as conn:
        before = conn.execute(query).all()
    response = expect(
        admin_request(auth_http, method, path, action, target, access),
        status,
        "PASSWORD_CHANGE_REQUIRED" if role == "limited" else None,
    )
    if status >= 400:
        assert set(response.json()) == {"code", "message"}
        with auth_schema.connect() as conn:
            if conn.execute(query).all() != before:
                pytest.fail("Denied operation changed user state", pytrace=False)


@pytest.mark.parametrize("role", ["ADMIN", "DOCTOR", "STAFF"])
def test_a3_personal_operations_for_each_role(auth_http, auth_user, role):
    _, email, password = auth_user(role)
    access, cookie, _ = credentials(expect(auth_http.login(email, password), 200))
    access, cookie, _ = credentials(
        expect(auth_http.request("POST", "/api/auth/refresh", refresh=cookie), 200)
    )
    assert (
        expect(auth_http.request("GET", "/api/auth/me", access=access), 200).json()[
            "role"
        ]
        == role
    )
    expect(
        auth_http.request(
            "POST",
            "/api/auth/change-password",
            access=access,
            json={"current_password": password, "new_password": f"A!{token_hex(12)}z"},
        ),
        204,
    )
    expect(auth_http.request("POST", "/api/auth/logout", refresh=cookie), 204)
    expect(auth_http.request("GET", "/api/auth/me", access=access), 401)


@pytest.mark.parametrize("credential", ["missing", "stale", "revoked"])
def test_a3_1_personal_routes_without_authority(
    auth_http, auth_user, auth_clock, credential
):
    access = cookie = None
    if credential != "missing":
        _, email, password = auth_user()
        access, cookie, _ = credentials(expect(auth_http.login(email, password), 200))
        if credential == "stale":
            auth_clock.advance(timedelta(minutes=30))
        else:
            expect(auth_http.request("POST", "/api/auth/logout", refresh=cookie), 204)
    expect(auth_http.request("GET", "/api/auth/me", access=access), 401)
    expect(auth_http.request("POST", "/api/auth/refresh", refresh=cookie), 401)
    expect(
        auth_http.request(
            "POST",
            "/api/auth/change-password",
            access=access,
            json={
                "current_password": "synthetic-current",
                "new_password": "synthetic-new",
            },
        ),
        401,
    )
    expect(auth_http.request("POST", "/api/auth/logout", refresh=cookie), 204)


@pytest.mark.parametrize("role", ["DOCTOR", "STAFF"])
def test_a3_2_role_injection_rejected_and_status_codes_distinct(
    auth_http, auth_user, role
):
    _, email, password = auth_user(role)
    access, _, _ = credentials(expect(auth_http.login(email, password), 200))
    expect(
        auth_http.request(
            "POST",
            "/api/auth/change-password",
            access=access,
            json={
                "current_password": password,
                "new_password": "synthetic-new",
                "role": "ADMIN",
            },
        ),
        422,
        "VALIDATION_ERROR",
    )
    expect(auth_http.request("GET", "/api/admin/users"), 401, "AUTHENTICATION_REQUIRED")
    expect(auth_http.request("GET", "/api/admin/users", access=access), 403)
    for _ in range(5):
        expect(auth_http.login(email, password + "x"), 401, "INVALID_CREDENTIALS")
    expect(auth_http.login(email, password), 429, "LOGIN_RATE_LIMITED")
    assert (
        expect(auth_http.request("GET", "/api/auth/me", access=access), 200).json()[
            "role"
        ]
        == role
    )


def test_a3_auth_only_does_not_publish_case_operations(auth_http_unseeded):
    paths = auth_http_unseeded.app.openapi()["paths"]
    assert not any(
        path.startswith(("/api/cases", "/api/medical-records")) for path in paths
    )
