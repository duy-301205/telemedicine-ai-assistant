import json
from pathlib import Path
from uuid import uuid4

from app.db.medical_record_models import MedicalCaseMember
from app.main import create_app
from tests.auth_fixtures import AuthHTTP
from tests.test_medical_record_schema import insert_case, insert_user
from tests.test_report_contract import _request
from tests.test_report_transactions import (
    auth_clock,
    auth_config,
    auth_db_engine,
    auth_env,
    auth_schema,
    medical_schema,
    report_case,
    report_db,
    xray_schema,
)

__all__ = [
    "auth_clock",
    "auth_config",
    "auth_db_engine",
    "auth_env",
    "auth_schema",
    "medical_schema",
    "report_case",
    "report_db",
    "xray_schema",
]

OPERATIONS = {
    "getReportWorkspace",
    "generateReport",
    "listReportHistory",
    "getReportVersion",
    "exportReportVersion",
}


def test_report_runtime_openapi():
    name = "specs/005-report-generation/contracts/report-generation.openapi.json"
    spec = json.loads(
        (Path(__file__).resolve().parents[2] / name).read_text(encoding="utf-8")
    )
    runtime = create_app(enable_auth=True).openapi()
    found = set()
    for path, route in spec["paths"].items():
        for method in ("get", "post"):
            operation = route.get(method)
            if not operation or operation["operationId"] not in OPERATIONS:
                continue
            assert path in runtime["paths"]
            actual = runtime["paths"][path][method]
            found.add(actual["operationId"])
            assert actual["operationId"] == operation["operationId"]
            assert set(actual["responses"]) == set(operation["responses"])
            assert "Cache-Control" in actual["responses"]["200"]["headers"]
            assert actual["security"]
    assert found == OPERATIONS


def test_report_http_flow_and_roles(report_db, report_case, auth_config, auth_clock):
    app = create_app(enable_auth=True)
    app.state.database_engine = report_db
    app.state.auth_config = auth_config
    app.state.auth_clock = auth_clock
    http = AuthHTTP(app, auth_config.origin)
    case, owner, doctor = report_case
    path = f"/api/medical-record/cases/{case}/reports"
    get = http.request("GET", path, access=doctor.token)
    assert get.status_code == 200 and get.headers["Cache-Control"] == "no-store"
    payload = {
        "sourceToken": get.json()["readiness"]["sourceToken"],
        "expectedCurrentReportId": None,
    }
    assert (
        http.request(
            "POST",
            path,
            access=doctor.token,
            json=payload,
            headers={"X-CSRF-Protection": "0"},
        ).json()["code"]
        == "CSRF_REJECTED"
    )
    first = http.request("POST", path, access=doctor.token, json=payload)
    assert first.status_code == 201
    report = first.json()["report"]
    assert "source_fingerprint" not in first.text and "documentDigest" not in first.text
    replay = http.request("POST", path, access=doctor.token, json=payload)
    assert replay.status_code == 200 and replay.json()["report"]["id"] == report["id"]
    assert (
        http.request("GET", path + "/history", access=doctor.token).json()["items"][0][
            "id"
        ]
        == report["id"]
    )
    assert (
        http.request("GET", path + f"/{report['id']}", access=doctor.token).json()[
            "report"
        ]
        == report
    )
    assert (
        http.request("GET", path + f"/{uuid4()}", access=doctor.token).json()["code"]
        == "NOT_FOUND"
    )
    with report_db.begin() as connection:
        staff = insert_user(connection, role="STAFF")
        admin = insert_user(connection, role="ADMIN")
        other = insert_case(connection, owner=owner)
        connection.execute(
            MedicalCaseMember.__table__.insert().values(
                case_id=case,
                user_id=staff,
                granted_by_user_id=owner,
                granted_at=auth_clock(),
            )
        )
    staff_token = _request(report_db, auth_config, auth_clock, staff).token
    admin_token = _request(report_db, auth_config, auth_clock, admin).token
    assert http.request("GET", path, access=staff_token).status_code == 200
    assert (
        http.request("POST", path, access=staff_token, json=payload).status_code == 403
    )
    assert http.request("GET", path, access=admin_token).status_code == 404
    other_path = f"/api/medical-record/cases/{other}/reports"
    assert (
        http.request(
            "GET", other_path + f"/{report['id']}", access=doctor.token
        ).status_code
        == 404
    )
    empty = http.request("GET", other_path, access=doctor.token).json()
    missing = http.request(
        "POST",
        other_path,
        access=doctor.token,
        json={
            "sourceToken": empty["readiness"]["sourceToken"],
            "expectedCurrentReportId": None,
        },
    )
    assert (
        missing.status_code == 409
        and missing.json()["code"] == "REPORT_NO_VALID_SOURCE"
    )
