import json
from hashlib import sha256
from pathlib import Path

import pytest

from app.main import create_app

CONTRACT = (
    Path(__file__).resolve().parents[2]
    / "specs/002-authentication-user-management/contracts/authentication.openapi.json"
)
APPROVED_SHA = "fdcc84b60f3063004caf07d769fa4153760470cf9f2c1370ff77c3f8cdc468b4"


def _normal(value, document):
    """Expand local references and remove only documentation-only annotations."""
    if isinstance(value, list):
        return [_normal(item, document) for item in value]
    if not isinstance(value, dict):
        return value
    if "$ref" in value:
        reference = document
        for part in value["$ref"].removeprefix("#/").split("/"):
            reference = reference[part]
        value = {**reference, **{k: v for k, v in value.items() if k != "$ref"}}
    result = {
        key: _normal(item, document)
        for key, item in value.items()
        if key not in {"title", "description", "examples"}
    }
    for key in ("required", "enum"):
        if isinstance(result.get(key), list):
            result[key].sort()
    if result.get("writeOnly") and result.get("format") == "password":
        result.pop("format")  # OpenAPI UI hint for a write-only password.
    if "default" in result and result["default"] is None and "anyOf" not in result:
        result.pop(
            "default"
        )  # Omitted PATCH fields use None internally, never accept JSON null.
    return result


def _operations(document):
    return {
        (path, method): operation
        for path, item in document["paths"].items()
        if path.startswith(("/api/auth/", "/api/admin/"))
        for method, operation in item.items()
        if method in {"get", "post", "patch", "put", "delete"}
    }


@pytest.fixture(scope="module")
def contracts():
    raw = CONTRACT.read_bytes()
    assert sha256(raw).hexdigest() == APPROVED_SHA
    approved = json.loads(raw)
    actual = create_app(enable_auth=True).openapi()
    return approved, actual


def test_feature_operation_surface_and_security_schemes_match(contracts):
    approved, actual = contracts
    assert approved["openapi"] == actual["openapi"] == "3.1.0"
    expected = _operations(approved)
    assert len(expected) == 13
    assert set(expected) == set(_operations(actual))
    assert _normal(approved["components"]["securitySchemes"], approved) == _normal(
        actual["components"]["securitySchemes"],
        actual,
    )


@pytest.mark.parametrize(
    "route",
    tuple(_operations(json.loads(CONTRACT.read_text(encoding="utf-8")))),
    ids=lambda item: f"{item[1]} {item[0]}",
)
def test_feature_openapi_operation_matches_approved_contract(contracts, route):
    approved, actual = contracts
    expected = _operations(approved)[route]
    generated = _operations(actual)[route]
    assert generated["operationId"] == expected["operationId"]

    def security(op):
        return sorted(
            json.dumps(entry, sort_keys=True) for entry in op.get("security", [])
        )

    assert security(generated) == security(expected)

    def parameters(operation, document):
        expanded = _normal(operation.get("parameters", []), document)
        return {
            (
                item["in"],
                item["name"].lower() if item["in"] == "header" else item["name"],
            ): item
            for item in expanded
        }

    assert parameters(generated, actual) == parameters(expected, approved)
    assert _normal(generated.get("requestBody"), actual) == _normal(
        expected.get("requestBody"), approved
    )
    assert _normal(generated["responses"], actual) == _normal(
        expected["responses"], approved
    )


def test_error_cookie_and_audit_actor_constraints(contracts):
    _, actual = contracts
    ops = _operations(actual)
    for path in ("/api/auth/refresh", "/api/auth/logout"):
        responses = ops[path, "post"]["responses"]
        for status, code in (
            ("422", "VALIDATION_ERROR"),
            ("409", "SESSION_CONTEXT_CHANGED"),
        ):
            body = responses[status]["content"]["application/json"]["schema"]
            assert body["properties"]["code"]["const"] == code
            assert "Set-Cookie" not in responses[status]["headers"]
    login = ops["/api/auth/login", "post"]["responses"]
    for status, code in (
        ("413", "LOGIN_BODY_TOO_LARGE"),
        ("429", "LOGIN_RATE_LIMITED"),
        ("503", "SERVICE_UNAVAILABLE"),
    ):
        assert (
            login[status]["content"]["application/json"]["schema"]["properties"][
                "code"
            ]["const"]
            == code
        )
    constraints = actual["components"]["schemas"]["AuditActor"]["allOf"]
    assert constraints[0]["then"]["properties"]["id"] == {"type": "null"}
    assert constraints[0]["else"]["properties"]["operator_ref"] == {"type": "null"}
    assert constraints[1]["then"]["properties"]["id"] == {"type": "null"}
