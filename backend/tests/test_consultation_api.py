import json
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr
from starlette.exceptions import HTTPException

from app.main import create_app
from app.modules.consultations.zoom_oauth import ZoomAdapter


@pytest.mark.parametrize(
    "operation_id",
    [
        "listConsultations",
        "createConsultation",
        "getConsultation",
        "updateConsultationPreparation",
        "startConsultation",
        "saveConsultationOutcome",
        "completeConsultation",
        "issueConsultationJoinConfig",
        "beginConsultationZoomAuthorization",
        "completeConsultationZoomAuthorization",
        "getDoctorReportWorkspace",
        "saveDoctorReportDraft",
        "confirmDoctorReport",
        "listConfirmedDoctorReports",
        "getConfirmedDoctorReport",
        "exportConfirmedDoctorReport",
    ],
)
def test_consultation_lifecycle_openapi_matches_contract(operation_id):
    contract_path = (
        Path(__file__).resolve().parents[2]
        / "specs/006-telemedicine-consultation/contracts/telemedicine-consultation.openapi.json"
    )
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    runtime = create_app(enable_auth=True).openapi()

    def dereference(value):
        if "$ref" not in value:
            return value
        target = contract
        for part in value["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        return target

    def parameters(entries):
        return {
            (entry["in"], entry["name"].lower()): entry.get("required", False)
            for entry in map(dereference, entries)
        }

    for path, methods in contract["paths"].items():
        for method, operation in methods.items():
            if not isinstance(operation, dict):
                continue
            name = operation.get("operationId")
            if name != operation_id:
                continue
            assert method in runtime["paths"].get(path, {}), f"Missing {method} {path}"
            actual = runtime["paths"][path][method]
            assert actual["operationId"] == name
            assert set(actual["responses"]) == set(operation["responses"])
            assert parameters(actual.get("parameters", [])) == parameters(
                methods.get("parameters", []) + operation.get("parameters", [])
            )
            for status, response in operation["responses"].items():
                expected_headers = dereference(response).get("headers", {})
                runtime_headers = actual["responses"][status].get("headers", {})
                assert set(map(str.lower, expected_headers)) <= set(
                    map(str.lower, runtime_headers)
                ), status
            if name == "completeConsultationZoomAuthorization":
                assert actual["security"] == []
            else:
                assert actual["security"]
            return
    pytest.fail(f"Operation missing from contract: {operation_id}")


@pytest.mark.parametrize("failure", ["redirect", "malformed", "timeout"])
def test_zoom_transport_fails_closed(failure, monkeypatch):
    monkeypatch.setenv("ZOOM_OAUTH_CLIENT_ID", "synthetic")
    monkeypatch.setenv("ZOOM_OAUTH_CLIENT_SECRET", "synthetic-secret")
    calls = []

    def provider(request):
        calls.append(str(request.url))
        if failure == "timeout":
            raise httpx.ReadTimeout("synthetic", request=request)
        if failure == "redirect":
            return httpx.Response(
                302, headers={"Location": "https://untrusted.example"}
            )
        return httpx.Response(200, content=b"not JSON")

    adapter = ZoomAdapter(httpx.MockTransport(provider))
    with pytest.raises(HTTPException) as error:
        adapter.exchange_authorization_code(
            code=SecretStr("synthetic-code"),
            redirect_uri="https://telemedicine.example/callback",
        )
    assert error.value.status_code == 503
    assert error.value.detail == "SERVICE_UNAVAILABLE"
    assert calls == ["https://zoom.us/oauth/token"]
