import json
from pathlib import Path

import pytest

from app.main import create_app

CONTRACT = (
    Path(__file__).resolve().parents[2]
    / "specs/003-medical-record/contracts/medical-record.openapi.json"
)
_DOCUMENT = json.loads(CONTRACT.read_text(encoding="utf-8"))
_CONSULTATION_DOCUMENT = json.loads(
    (
        CONTRACT.parents[2]
        / "006-telemedicine-consultation/contracts/telemedicine-consultation.openapi.json"
    ).read_text(encoding="utf-8")
)
_CONSULTATION_OPERATIONS = {
    (path, method)
    for path, item in _CONSULTATION_DOCUMENT["paths"].items()
    for method in item
    if method in {"get", "post", "put", "delete"}
}
_CASE_OPERATIONS = {
    (path, method): (item, operation)
    for path, item in _DOCUMENT["paths"].items()
    for method, operation in item.items()
    if method in {"get", "post", "put", "delete"}
    and "Document" not in operation["operationId"]
    and "Extraction" not in operation["operationId"]
}


def _resolve(document, node):
    if "$ref" not in node:
        return node
    value = document
    for key in node["$ref"].removeprefix("#/").split("/"):
        value = value[key]
    return value


def _enum(schema):
    return set(schema.get("enum", [schema.get("const")]))


def _constraints(schema):
    if "anyOf" in schema:
        schema = next(
            variant for variant in schema["anyOf"] if variant["type"] != "null"
        )
    return {
        key: schema[key]
        for key in (
            "type",
            "format",
            "minimum",
            "maximum",
            "maxLength",
        )
        if key in schema
    }


@pytest.fixture(scope="module")
def live():
    return create_app(enable_auth=True).openapi()


def test_case_route_surface(live):
    assert len(_CASE_OPERATIONS) == 9
    paths = {
        (path, method)
        for path, item in live["paths"].items()
        if path.startswith("/api/medical-record/")
        and "/documents" not in path
        and "/xray" not in path
        and "/reports" not in path
        for method in item
        if method in {"get", "post", "put", "delete"}
        and (path, method) not in _CONSULTATION_OPERATIONS
    }
    assert paths == set(_CASE_OPERATIONS)
    assert not any(
        path.startswith("/api/medical-record/")
        for path in create_app().openapi()["paths"]
    )


@pytest.mark.parametrize("key", tuple(_CASE_OPERATIONS))
def test_case_operation_matches_contract(live, key):
    path, method = key
    item, expected = _CASE_OPERATIONS[key]
    actual = live["paths"][path][method]
    assert actual["operationId"] == expected["operationId"]
    assert actual["security"] == _DOCUMENT["security"]

    def parameters(doc, path_parameters, operation):
        return {
            (p["in"], p["name"]): p
            for entry in path_parameters + operation.get("parameters", [])
            for p in [_resolve(doc, entry)]
        }

    expected_params = parameters(_DOCUMENT, item.get("parameters", []), expected)
    actual_params = parameters(live, [], actual)
    assert set(actual_params) == set(expected_params)
    for key, wanted in expected_params.items():
        found = actual_params[key]
        assert found.get("required", False) == wanted.get("required", False)
        assert _constraints(found["schema"]) == _constraints(wanted["schema"])
        assert _enum(found["schema"]) == _enum(wanted["schema"])

    if "requestBody" in expected:

        def payload(doc, op):
            body = op["requestBody"]
            assert body["required"]
            return _resolve(doc, body["content"]["application/json"]["schema"])

        x, y = payload(_DOCUMENT, expected), payload(live, actual)
        assert x["required"] == y["required"] == ["responsible_doctor_id"]
        assert x["additionalProperties"] is y["additionalProperties"] is False
        assert x["properties"]["responsible_doctor_id"]["nullable"]
        assert {"type": "null"} in y["properties"]["responsible_doctor_id"]["anyOf"]
        assert _constraints(x["properties"]["responsible_doctor_id"]) == _constraints(
            y["properties"]["responsible_doctor_id"]
        )
    else:
        assert "requestBody" not in actual

    assert set(actual["responses"]) == set(expected["responses"])
    for status, ref in expected["responses"].items():
        wanted, found = _resolve(_DOCUMENT, ref), actual["responses"][status]
        assert set(wanted["headers"]) == set(found["headers"])
        for name in wanted["headers"]:
            w = _resolve(_DOCUMENT, wanted["headers"][name])["schema"]
            f = _resolve(live, found["headers"][name])["schema"]
            assert _constraints(f) == _constraints(w)
            assert _enum(f) == _enum(w)
        if int(status) >= 400:
            a = wanted["content"]["application/json"]["schema"]
            b = found["content"]["application/json"]["schema"]
            assert set(a["required"]) == set(b["required"]) == {"code", "message"}
            assert a["additionalProperties"] is b["additionalProperties"] is False
            assert _enum(a["properties"]["code"]) == _enum(b["properties"]["code"])
        elif status == "204":
            assert "content" not in found
        else:
            wanted_schema = _resolve(
                _DOCUMENT, wanted["content"]["application/json"]["schema"]
            )
            found_schema = _resolve(
                live, found["content"]["application/json"]["schema"]
            )
            if actual["operationId"] == "getCaseSummary":

                def variants(doc, schema):
                    result = {}
                    for ref in schema["anyOf"]:
                        variant = _resolve(doc, ref)
                        assert variant["additionalProperties"] is False
                        assert set(variant["required"]) == set(variant["properties"])
                        result[ref["$ref"]] = {
                            name: _constraints(field)
                            for name, field in variant["properties"].items()
                        }
                    return result

                assert variants(_DOCUMENT, wanted_schema) == variants(
                    live, found_schema
                )
                continue
            if actual["operationId"] == "listCases":
                for doc, schema in ((_DOCUMENT, wanted_schema), (live, found_schema)):
                    item = _resolve(doc, schema["properties"]["items"]["items"])
                    assert item["additionalProperties"] is False
                    assert set(item["required"]) == set(item["properties"])
                    assert set(item["required"]) == {
                        "id",
                        "created_at",
                        "case_code",
                        "has_document",
                        "has_xray",
                        "has_confirmed_report",
                        "active_consultation_state",
                    }
            if actual["operationId"] == "listCaseAssignees":
                base, restriction = wanted_schema["allOf"]
                wanted_schema = _resolve(_DOCUMENT, base)
                role = restriction["properties"]["items"]["items"]["allOf"][1]
                items = found_schema["properties"]["items"]["items"]
                found_role = _resolve(live, items)["properties"]["role"]
                assert _enum(found_role) == _enum(role["properties"]["role"])
            assert (
                wanted_schema["additionalProperties"]
                is found_schema["additionalProperties"]
                is False
            )
            assert set(wanted_schema["required"]) == set(found_schema["required"])
            assert set(wanted_schema["properties"]) == set(found_schema["properties"])
