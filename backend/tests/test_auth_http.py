from secrets import token_hex
from uuid import uuid4

import pytest
from fastapi import HTTPException, Request, Response
from pydantic import BaseModel

from app.core.auth_http import require_session_context
from tests.auth_fixtures import expect, secrets_absent

pytest_plugins = ("tests.auth_fixtures",)


@pytest.mark.parametrize("operation", ["refresh", "logout"])
@pytest.mark.parametrize(
    "case,status,code",
    [
        ("origin", 403, "CSRF_REJECTED"),
        ("csrf", 403, "CSRF_REJECTED"),
        ("bad_uuid", 422, "VALIDATION_ERROR"),
        ("wrong_session", 409, "SESSION_CONTEXT_CHANGED"),
        ("same_session", 204, None),
        ("no_context", 204, None),
        ("credential_conflict", 409, "SESSION_CONTEXT_CHANGED"),
    ],
)
def test_auth_http_checks_before_session_side_effects(
    auth_http_unseeded,
    operation,
    case,
    status,
    code,
):
    path = f"/api/auth/{operation}"
    session = uuid4()
    writes = []
    other_session = uuid4()

    @auth_http_unseeded.app.post(path)
    def session_route(request: Request):
        sessions = (
            (session, other_session) if case == "credential_conflict" else (session,)
        )
        require_session_context(request, *sessions)
        writes.append(session)
        response = Response(status_code=204)
        response.delete_cookie("refresh_token", path="/api/auth")
        return response

    headers = {
        "origin": {"Origin": "https://wrong.example"},
        "csrf": {"X-CSRF-Protection": "0"},
        "bad_uuid": {"X-Expected-Session": "not-a-uuid"},
        "wrong_session": {"X-Expected-Session": str(other_session)},
        "same_session": {"X-Expected-Session": str(session)},
        "no_context": {},
        "credential_conflict": {},
    }[case]
    response = expect(
        auth_http_unseeded.request("POST", path, headers=headers), status, code
    )
    assert len(writes) == (status == 204)
    assert ("Set-Cookie" in response.headers) is (status == 204)


class SyntheticBody(BaseModel):
    count: int


@pytest.mark.parametrize(
    "mode,status,code",
    [
        ("validation", 422, "VALIDATION_ERROR"),
        ("unknown_http_detail", 403, "ACCESS_DENIED"),
        ("unexpected_error", 503, "SERVICE_UNAVAILABLE"),
    ],
)
def test_auth_http_never_echoes_inputs_or_raw_exceptions(
    auth_http_unseeded,
    caplog,
    mode,
    status,
    code,
):
    marker = token_hex(16)
    path = "/api/admin/example"

    @auth_http_unseeded.app.post(path)
    def endpoint(body: SyntheticBody):
        if mode == "unknown_http_detail":
            raise HTTPException(403, detail=marker, headers={"X-Unsafe": marker})
        raise RuntimeError(marker)

    result = expect(
        auth_http_unseeded.request(
            "POST",
            path,
            json={"count": marker if mode == "validation" else 1},
            headers={"Authorization": f"Bearer {marker}"},
        ),
        status,
        code,
    )
    secrets_absent((marker,), result.text, str(result.headers), caplog.text)
