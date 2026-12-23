import json
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory

from app.db.medical_record_models import MedicalCaseMember
from app.main import create_app
from tests.auth_fixtures import AuthHTTP
from tests.test_consultation_models import apply_consultation
from tests.test_medical_record_schema import insert_case, insert_user
from tests.test_report_contract import _request
from tests.test_report_models import apply_report
from tests.test_report_sources import _medical
from tests.test_xray_models import (
    auth_clock,
    auth_config,
    auth_db_engine,
    auth_env,
    auth_schema,
    medical_schema,
    xray_schema,
)


@pytest.fixture
def report_db(xray_schema):
    config = Config()
    config.set_main_option("script_location", "migrations")
    scripts = ScriptDirectory.from_config(config)
    with xray_schema.begin() as connection:
        apply_report(connection)
        with Operations.context(MigrationContext.configure(connection)):
            scripts.get_revision("0006_report_audit").module.upgrade()
        apply_consultation(connection)
    return xray_schema


@pytest.fixture
def report_case(report_db, auth_config, auth_clock):
    with report_db.begin() as connection:
        owner = insert_user(connection)
        case = insert_case(connection, owner=owner)
        _medical(connection, case, "valid")
    return case, owner, _request(report_db, auth_config, auth_clock, owner)


__all__ = [
    "auth_clock",
    "auth_config",
    "auth_db_engine",
    "auth_env",
    "auth_schema",
    "medical_schema",
    "xray_schema",
    "report_db",
    "report_case",
]

OPERATIONS = {
    "getDoctorReportWorkspace",
    "saveDoctorReportDraft",
    "confirmDoctorReport",
    "listConfirmedDoctorReports",
    "getConfirmedDoctorReport",
}


def test_runtime_openapi_exposes_the_five_doctor_report_operations():
    contract_path = (
        Path(__file__).resolve().parents[2]
        / "specs/006-telemedicine-consultation/contracts/telemedicine-consultation.openapi.json"
    )
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    runtime = create_app(enable_auth=True).openapi()
    found = set()
    for path, methods in contract["paths"].items():
        for method, operation in methods.items():
            if (
                not isinstance(operation, dict)
                or operation.get("operationId") not in OPERATIONS
            ):
                continue
            operation_id = operation["operationId"]
            found.add(operation_id)
            actual = runtime["paths"][path][method]
            assert actual["operationId"] == operation_id
            assert set(actual["responses"]) == set(operation["responses"])
            success_status = "201" if operation_id == "confirmDoctorReport" else "200"
            assert "Cache-Control" in actual["responses"][success_status]["headers"]
            assert actual["security"]
    assert found == OPERATIONS


def test_doctor_report_http_flow_csrf_and_resource_scope(
    report_db, report_case, auth_config, auth_clock
):
    app = create_app(enable_auth=True)
    app.state.database_engine = report_db
    app.state.auth_config = auth_config
    app.state.auth_clock = auth_clock
    http = AuthHTTP(app, auth_config.origin)
    case, owner, doctor = report_case
    reports_path = f"/api/medical-record/cases/{case}/reports"
    workspace = http.request("GET", reports_path, access=doctor.token).json()
    generated = http.request(
        "POST",
        reports_path,
        access=doctor.token,
        json={
            "sourceToken": workspace["readiness"]["sourceToken"],
            "expectedCurrentReportId": None,
        },
    )
    assert generated.status_code == 201
    ai_id = generated.json()["report"]["id"]
    statement_id = generated.json()["report"]["statements"][0]["id"]
    base = f"/api/medical-record/cases/{case}/doctor-reports"
    selected = http.request(
        "GET", base, access=doctor.token, params={"aiReportId": ai_id}
    )
    assert selected.status_code == 200
    assert selected.json()["selectedSource"]["canConfirm"] is True
    draft_path = f"{base}/ai/{ai_id}/draft"
    body = {
        "expectedRevision": 0,
        "content": {
            "edits": [{"statementId": statement_id, "replacement": "Reviewed."}],
            "notes": None,
        },
    }
    assert (
        http.request(
            "PUT",
            draft_path,
            access=doctor.token,
            json=body,
            headers={"X-CSRF-Protection": "0", "Idempotency-Key": str(uuid4())},
        ).json()["code"]
        == "CSRF_REJECTED"
    )
    draft = http.request(
        "PUT",
        draft_path,
        access=doctor.token,
        json=body,
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert draft.status_code == 200 and draft.json()["revision"] == 1
    confirmed = http.request(
        "POST",
        f"{base}/ai/{ai_id}/draft/confirm",
        access=doctor.token,
        json={
            "expectedDraftRevision": 1,
            "expectedCurrentConfirmedReportId": None,
        },
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert confirmed.status_code == 201
    confirmed_id = confirmed.json()["summary"]["id"]
    assert (
        http.request(
            "GET", f"{base}/confirmed/{confirmed_id}", access=doctor.token
        ).status_code
        == 200
    )
    with report_db.begin() as connection:
        staff = insert_user(connection, role="STAFF")
        admin = insert_user(connection, role="ADMIN")
        other_case = insert_case(connection, owner=owner)
        connection.execute(
            MedicalCaseMember.__table__.insert().values(
                case_id=case,
                user_id=staff,
                granted_by_user_id=owner,
                granted_at=auth_clock(),
            )
        )
    staff_auth = _request(report_db, auth_config, auth_clock, staff)
    admin_auth = _request(report_db, auth_config, auth_clock, admin)
    assert http.request("GET", base, access=staff_auth.token).status_code == 200
    assert (
        http.request(
            "PUT",
            draft_path,
            access=staff_auth.token,
            json=body,
            headers={"Idempotency-Key": str(uuid4())},
        ).status_code
        == 403
    )
    assert http.request("GET", base, access=admin_auth.token).status_code == 404
    other = f"/api/medical-record/cases/{other_case}/doctor-reports/confirmed/{confirmed_id}"
    assert http.request("GET", other, access=doctor.token).status_code == 404


def test_partial_medical_only_review_required(
    report_db, report_case, auth_config, auth_clock
):
    from sqlalchemy import select

    from app.db.medical_record_models import MedicalExtraction

    case, _, doctor = report_case
    t = MedicalExtraction.__table__
    with report_db.begin() as conn:
        row = conn.execute(select(t)).mappings().one()
        groups = row["groups"]
        states = {
            k: "partial" if k == "symptoms" else "documented" if v else "unverified"
            for k, v in groups.items()
        }
        attempt = dict(
            source="gemini",
            status="failed",
            error_code="INVALID_EXTRACTION",
            model="test",
            prompt_version="extraction_v6",
            pipeline_key="a" * 64,
            attempted_at=row["updated_at"].isoformat(),
            partial=dict(groups=groups, group_status=states),
        )
        conn.execute(
            t.update()
            .where(t.c.document_id == row["document_id"])
            .values(
                source="gemini",
                status="failed",
                error_code="INVALID_EXTRACTION",
                groups=None,
                pipeline_key="a" * 64,
                last_attempt=attempt,
            )
        )
    app = create_app(enable_auth=True)
    app.state.database_engine = report_db
    app.state.auth_config = auth_config
    app.state.auth_clock = auth_clock
    http = AuthHTTP(app, auth_config.origin)

    def call(method, url, **kwargs):
        return http.request(
            method,
            url,
            access=doctor.token,
            headers={"Idempotency-Key": str(uuid4())},
            **kwargs,
        )

    base = f"/api/medical-record/cases/{case}"
    extraction = call("GET", f"{base}/documents/{row['document_id']}/extraction")
    assert extraction.json()["status"] == "partial"
    readiness = call("GET", base + "/reports").json()["readiness"]
    assert readiness["medicalRecord"] == "partial" and readiness["canGenerate"]
    result = call(
        "POST",
        base + "/reports",
        json={"sourceToken": readiness["sourceToken"], "expectedCurrentReportId": None},
    )
    assert result.status_code == 201
    report = result.json()["report"]
    assert report["checklist"][0]["id"] == "chk-mt1-partial"
    assert len(report["statements"]) == 4
    assert {"group": "allergies", "reason": "unverified"} in report["gaps"]
    draft = f"{base}/doctor-reports/ai/{report['id']}/draft"
    for rev, notes in enumerate(
        [None, "Reviewed missing allergy information and symptoms"], 1
    ):
        body = {"expectedRevision": rev - 1, "content": {"edits": [], "notes": notes}}
        assert call("PUT", draft, json=body).status_code == 200
        payload = {
            "expectedDraftRevision": rev,
            "expectedCurrentConfirmedReportId": None,
        }
        blocked = call("POST", draft + "/confirm", json=payload)
        assert (
            blocked.status_code == 409
            and blocked.json()["code"] == "PARTIAL_REVIEW_REQUIRED"
        )
        confirmed = call(
            "POST", draft + "/confirm", json={**payload, "partialReviewed": True}
        )
        assert confirmed.status_code == (201 if notes else 409)
