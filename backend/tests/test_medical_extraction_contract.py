from pathlib import Path

import pytest

from app.modules.extraction import service
from app.modules.extraction.provider import (
    ExtractionUnavailableError,
)
from tests.auth_fixtures import expect
from tests.test_case_authorization import (
    auth_clock,
    auth_config,
    auth_db_engine,
    auth_env,
    auth_production_http,
    auth_schema,
    medical_schema,
)
from tests.test_medical_case_contract import (
    _CONSULTATION_OPERATIONS,
    _DOCUMENT,
    _enum,
    _resolve,
    live,
)
from tests.test_medical_cases import _create, scenario, setup
from tests.test_medical_document_contract import _upload, pdf_bytes, root

__all__ = [
    "auth_clock",
    "auth_config",
    "auth_db_engine",
    "auth_env",
    "auth_production_http",
    "auth_schema",
    "live",
    "medical_schema",
    "root",
    "scenario",
    "setup",
]

_FIXTURES_DIR = Path(__file__).resolve().parents[1] / "app/modules/extraction/fixtures"
_EXTRACTION_PATH = (
    "/api/medical-record/cases/{caseId}/documents/{documentId}/extraction"
)


@pytest.mark.parametrize("method", ["get", "post"])
def test_extraction_openapi_matches_contract(live, method):
    expected = _DOCUMENT["paths"][_EXTRACTION_PATH][method]
    actual = live["paths"][_EXTRACTION_PATH][method]
    assert expected["operationId"] == actual["operationId"]
    assert actual["security"] == _DOCUMENT["security"]

    expected_params = (
        _DOCUMENT["paths"][_EXTRACTION_PATH].get("parameters", [])
        + expected["parameters"]
    )
    assert {
        (_resolve(_DOCUMENT, p)["in"], _resolve(_DOCUMENT, p)["name"])
        for p in expected_params
    } == {(p["in"], p["name"]) for p in actual["parameters"]}
    assert actual.get("requestBody") is None
    assert set(actual["responses"]) == set(expected["responses"])

    for status, spec in expected["responses"].items():
        wanted = _resolve(_DOCUMENT, spec)
        found = actual["responses"][status]
        assert set(wanted["headers"]) == set(found["headers"])
        for key in wanted["headers"]:
            expected_header = _resolve(_DOCUMENT, wanted["headers"][key])["schema"]
            actual_header = _resolve(live, found["headers"][key])["schema"]
            assert actual_header["type"] == expected_header["type"]
            assert _enum(actual_header) == _enum(expected_header)
        if int(status) >= 400:
            a = wanted["content"]["application/json"]["schema"]
            b = found["content"]["application/json"]["schema"]
            assert set(a["required"]) == set(b["required"]) == {"code", "message"}
            assert _enum(a["properties"]["code"]) == _enum(b["properties"]["code"])


def test_all_thirteen_medical_record_operations_registered(live):
    medical_ops = {
        (path, method)
        for path, item in live["paths"].items()
        if path.startswith("/api/medical-record/")
        and "/xray" not in path
        and "/reports" not in path
        for method in item
        if method in {"get", "post", "put", "delete"}
        and (path, method) not in _CONSULTATION_OPERATIONS
    }
    expected_ops = {
        (path, method)
        for path, item in _DOCUMENT["paths"].items()
        for method in item
        if method in {"get", "post", "put", "delete"}
    }
    assert medical_ops == expected_ops
    assert len(medical_ops) == 13


def test_extraction_runtime_contract_states_and_access(scenario, root, monkeypatch):
    _, _, send, _ = scenario
    _, path = _create(send, "owner")
    fixture_pdf = (_FIXTURES_DIR / "synthetic_case_primary.pdf").read_bytes()
    doc = expect(_upload(send, path, fixture_pdf), 201).json()
    ext_url = f"{path}/documents/{doc['id']}/extraction"

    # Auth and CSRF checks.
    expect(send(None, "GET", ext_url), 401, "AUTHENTICATION_REQUIRED")
    expect(send(None, "POST", ext_url), 401, "AUTHENTICATION_REQUIRED")
    expect(
        send("owner", "POST", ext_url, headers={"X-CSRF-Protection": "0"}),
        403,
        "CSRF_REJECTED",
    )
    expect(send("admin", "GET", ext_url), 404, "NOT_FOUND")
    expect(send("admin", "POST", ext_url), 404, "NOT_FOUND")

    # Initial GET returns not_started with no-store.
    initial = expect(send("owner", "GET", ext_url), 200)
    assert initial.headers["Cache-Control"] == "no-store"
    assert initial.json() == {
        "document_id": doc["id"],
        "source": "mock",
        "status": "not_started",
    }

    # Non-empty POST body returns 422 VALIDATION_ERROR.
    expect(
        send("owner", "POST", ext_url, json={"unexpected": True}),
        422,
        "VALIDATION_ERROR",
    )

    # Provider unavailable -> 503 EXTRACTION_UNAVAILABLE, GET returns failed.
    class FailingProvider:
        def extract(self, _doc):
            raise ExtractionUnavailableError("temporary")

    original_provider = service._DEFAULT_PROVIDER
    monkeypatch.setattr(service, "_DEFAULT_PROVIDER", FailingProvider())
    err = expect(send("owner", "POST", ext_url), 503, "EXTRACTION_UNAVAILABLE")
    assert err.headers["Cache-Control"] == "no-store"
    failed = expect(send("owner", "GET", ext_url), 200).json()
    assert failed == {
        "document_id": doc["id"],
        "source": "mock",
        "status": "failed",
        "error": {"code": "EXTRACTION_UNAVAILABLE", "retryable": True},
    }

    # Restore mock provider -> POST succeeds, GET returns succeeded.
    monkeypatch.setattr(service, "_DEFAULT_PROVIDER", original_provider)
    ok = expect(send("owner", "POST", ext_url), 200)
    assert ok.headers["Cache-Control"] == "no-store"
    body = ok.json()
    assert body["status"] == "succeeded"
    assert body["source"] == "mock"
    assert set(body["groups"]) == set(service.GROUP_KEYS)
    assert expect(send("owner", "GET", ext_url), 200).json() == body

    # Unmatched PDF -> POST returns no_fixture.
    _, other_path = _create(send, "owner")
    other_doc = expect(_upload(send, other_path, pdf_bytes(1)), 201).json()
    other_ext = f"{other_path}/documents/{other_doc['id']}/extraction"
    nf = expect(send("owner", "POST", other_ext), 200)
    assert nf.headers["Cache-Control"] == "no-store"
    assert nf.json() == {
        "document_id": other_doc["id"],
        "source": "mock",
        "status": "no_fixture",
        "groups": {key: [] for key in service.GROUP_KEYS},
    }


def test_real_ai_extraction_contract_schemas_registered(live):
    post_op = live["paths"][_EXTRACTION_PATH]["post"]
    assert set(post_op["responses"]) >= {
        "200",
        "401",
        "403",
        "404",
        "409",
        "422",
        "500",
        "503",
    }
    schemas = live["components"]["schemas"]
    assert "ExtractionProvenance" in schemas
    assert "ExtractionAttempt" in schemas
    failed_schema = _resolve(live, schemas["ExtractionFailed"])
    error_schema = _resolve(live, failed_schema["properties"]["error"])
    error_codes = _enum(error_schema["properties"]["code"])
    assert {
        "EXTRACTION_UNAVAILABLE",
        "INVALID_EXTRACTION",
        "STORAGE_UNAVAILABLE",
        "EXTRACTION_TIMEOUT",
        "EXTRACTION_CONFIG",
        "EXTRACTION_QUOTA",
        "UNSUPPORTED_DOCUMENT",
        "UNVERIFIED_SOURCE",
    }.issubset(error_codes)
