"""Integration and contract tests for confirmed doctor report PDF/JSON export API."""

import io
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pypdf import PdfReader
from sqlalchemy import select

from app.db.auth_models import AuditLog
from app.db.medical_record_models import MedicalCaseMember
from app.main import create_app
from app.modules.authorization.dependencies import Role
from app.modules.consultations import report_service
from app.modules.consultations.schemas import ConfirmedDetail, DoctorContent
from app.modules.reports.export import ReportExportError
from tests.auth_fixtures import AuthHTTP
from tests.test_doctor_report_api import (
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
from tests.test_medical_record_schema import insert_case, insert_user
from tests.test_report_contract import _request
from tests.test_report_sources import _xray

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


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def test_runtime_openapi_exposes_export_confirmed_doctor_report_operation():
    contract_path = (
        Path(__file__).resolve().parents[2]
        / "specs/006-telemedicine-consultation/contracts/telemedicine-consultation.openapi.json"
    )
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    runtime = create_app(enable_auth=True).openapi()

    path = "/api/medical-record/cases/{caseId}/doctor-reports/confirmed/{confirmedReportId}/export/{format}"
    expected = contract["paths"][path]["get"]
    actual = runtime["paths"][path]["get"]

    assert actual["operationId"] == "exportConfirmedDoctorReport"
    assert set(actual["responses"]) == set(expected["responses"])
    assert "Cache-Control" in actual["responses"]["200"]["headers"]
    assert "Content-Disposition" in actual["responses"]["200"]["headers"]
    assert "application/pdf" in actual["responses"]["200"]["content"]
    assert "application/json" in actual["responses"]["200"]["content"]
    assert actual["security"]


def test_export_confirmed_pdf_json_headers_audit_and_snapshot_consistency(
    report_db, report_case, auth_config, auth_clock
):
    app = create_app(enable_auth=True)
    app.state.database_engine = report_db
    app.state.auth_config = auth_config
    app.state.auth_clock = auth_clock
    http = AuthHTTP(app, auth_config.origin)

    case, owner, doctor = report_case
    reports_path = f"/api/medical-record/cases/{case}/reports"
    ws1 = http.request("GET", reports_path, access=doctor.token).json()
    gen1 = http.request(
        "POST",
        reports_path,
        access=doctor.token,
        json={
            "sourceToken": ws1["readiness"]["sourceToken"],
            "expectedCurrentReportId": None,
        },
    )
    assert gen1.status_code == 201
    ai1_id = gen1.json()["report"]["id"]
    stmt1_id = gen1.json()["report"]["statements"][0]["id"]

    base = f"/api/medical-record/cases/{case}/doctor-reports"
    draft_path1 = f"{base}/ai/{ai1_id}/draft"
    v1_text = "Nhận định bác sĩ phiên bản 1: theo dõi triệu chứng hô hấp."
    draft1 = http.request(
        "PUT",
        draft_path1,
        access=doctor.token,
        json={
            "expectedRevision": 0,
            "content": {
                "edits": [{"statementId": stmt1_id, "replacement": v1_text}],
                "notes": "Ghi chú xác nhận v1.",
            },
        },
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert draft1.status_code == 200

    confirm1 = http.request(
        "POST",
        f"{draft_path1}/confirm",
        access=doctor.token,
        json={"expectedDraftRevision": 1, "expectedCurrentConfirmedReportId": None},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert confirm1.status_code == 201
    confirmed1_id = confirm1.json()["summary"]["id"]

    # Scenario A: doctor edits draft to revision 2 after confirming v1.
    draft2 = http.request(
        "PUT",
        draft_path1,
        access=doctor.token,
        json={
            "expectedRevision": 1,
            "content": {
                "edits": [
                    {
                        "statementId": stmt1_id,
                        "replacement": "Nháp mới revision 2 chưa xác nhận.",
                    }
                ],
                "notes": "Nháp mới chưa xác nhận.",
            },
        },
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert draft2.status_code == 200

    export_v1_json = http.request(
        "GET",
        f"{base}/confirmed/{confirmed1_id}/export/json",
        access=doctor.token,
    )
    assert export_v1_json.status_code == 200
    assert export_v1_json.headers["content-type"].startswith("application/json")
    assert export_v1_json.headers["cache-control"] == "no-store"
    assert (
        export_v1_json.headers["content-disposition"]
        == f'attachment; filename="doctor-report-{confirmed1_id}.json"'
    )
    v1_detail = ConfirmedDetail.model_validate(export_v1_json.json())
    assert v1_detail.summary.version == 1
    assert v1_detail.statements[0].text == v1_text
    assert v1_detail.statements[0].origin == "DOCTOR_AUTHORED"
    assert v1_detail.content.notes == "Ghi chú xác nhận v1."

    export_v1_pdf = http.request(
        "GET",
        f"{base}/confirmed/{confirmed1_id}/export/pdf",
        access=doctor.token,
    )
    assert export_v1_pdf.status_code == 200
    assert export_v1_pdf.headers["content-type"].startswith("application/pdf")
    assert export_v1_pdf.headers["cache-control"] == "no-store"
    assert (
        export_v1_pdf.headers["content-disposition"]
        == f'attachment; filename="doctor-report-{confirmed1_id}.pdf"'
    )
    assert export_v1_pdf.content.startswith(b"%PDF-")
    v1_pdf_text = _extract_pdf_text(export_v1_pdf.content)
    assert v1_text in v1_pdf_text
    assert "Nháp mới revision 2 chưa xác nhận" not in v1_pdf_text

    # Scenario B & C: X-ray source added -> regenerate AI report -> confirm v2.
    with report_db.begin() as connection:
        _xray(connection, case, owner, "valid")
    ws2 = http.request("GET", reports_path, access=doctor.token).json()
    gen2 = http.request(
        "POST",
        reports_path,
        access=doctor.token,
        json={
            "sourceToken": ws2["readiness"]["sourceToken"],
            "expectedCurrentReportId": ai1_id,
        },
    )
    assert gen2.status_code == 201
    ai2_id = gen2.json()["report"]["id"]
    stmt2_id = gen2.json()["report"]["statements"][0]["id"]
    v2_text = "Nhận định bác sĩ phiên bản 2: đã đối chiếu hồ sơ cập nhật."

    draft_v2 = http.request(
        "PUT",
        f"{base}/ai/{ai2_id}/draft",
        access=doctor.token,
        json={
            "expectedRevision": 0,
            "content": {
                "edits": [{"statementId": stmt2_id, "replacement": v2_text}],
                "notes": "Ghi chú xác nhận v2.",
            },
        },
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert draft_v2.status_code == 200
    confirm2 = http.request(
        "POST",
        f"{base}/ai/{ai2_id}/draft/confirm",
        access=doctor.token,
        json={
            "expectedDraftRevision": 1,
            "expectedCurrentConfirmedReportId": confirmed1_id,
        },
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert confirm2.status_code == 201
    confirmed2_id = confirm2.json()["summary"]["id"]

    # Historical v1 export preserves v1 snapshot & provenance while marking stale/non-current.
    hist_v1_json = http.request(
        "GET",
        f"{base}/confirmed/{confirmed1_id}/export/json",
        access=doctor.token,
    )
    assert hist_v1_json.status_code == 200
    hist_v1 = ConfirmedDetail.model_validate(hist_v1_json.json())
    assert hist_v1.summary.version == 1
    assert hist_v1.summary.isCurrent is False
    assert hist_v1.summary.source.isCurrent is False
    assert hist_v1.summary.source.stale is True
    assert hist_v1.statements[0].text == v1_text

    hist_v1_pdf = http.request(
        "GET",
        f"{base}/confirmed/{confirmed1_id}/export/pdf",
        access=doctor.token,
    )
    assert hist_v1_pdf.status_code == 200
    hist_v1_pdf_text = _extract_pdf_text(hist_v1_pdf.content)
    assert v1_text in hist_v1_pdf_text
    assert v2_text not in hist_v1_pdf_text

    # Current v2 export returns v2 content.
    curr_v2_json = http.request(
        "GET",
        f"{base}/confirmed/{confirmed2_id}/export/json",
        access=doctor.token,
    )
    assert curr_v2_json.status_code == 200
    curr_v2 = ConfirmedDetail.model_validate(curr_v2_json.json())
    assert curr_v2.summary.version == 2
    assert curr_v2.summary.isCurrent is True
    assert curr_v2.statements[0].text == v2_text

    # Audit log records DOCTOR_REPORT_EXPORTED without sensitive clinical text.
    with report_db.connect() as connection:
        audits = (
            connection.execute(
                select(AuditLog).where(
                    AuditLog.case_id == case,
                    AuditLog.action == "DOCTOR_REPORT_EXPORTED",
                )
            )
            .mappings()
            .all()
        )
    assert len(audits) == 5
    assert all(row["outcome"] == "SUCCESS" for row in audits)
    assert all(row["actor_user_id"] == owner for row in audits)


@pytest.fixture
def confirmed_export(report_db, report_case, auth_config, auth_clock):
    app = create_app(enable_auth=True)
    app.state.database_engine = report_db
    app.state.auth_config = auth_config
    app.state.auth_clock = auth_clock
    http = AuthHTTP(app, auth_config.origin)

    case, owner, doctor = report_case
    reports_path = f"/api/medical-record/cases/{case}/reports"
    ws = http.request("GET", reports_path, access=doctor.token).json()
    ai_id = http.request(
        "POST",
        reports_path,
        access=doctor.token,
        json={
            "sourceToken": ws["readiness"]["sourceToken"],
            "expectedCurrentReportId": None,
        },
    ).json()["report"]["id"]
    base = f"/api/medical-record/cases/{case}/doctor-reports"
    http.request(
        "PUT",
        f"{base}/ai/{ai_id}/draft",
        access=doctor.token,
        json={"expectedRevision": 0, "content": {"edits": [], "notes": "OK"}},
        headers={"Idempotency-Key": str(uuid4())},
    )
    confirmed_id = http.request(
        "POST",
        f"{base}/ai/{ai_id}/draft/confirm",
        access=doctor.token,
        json={"expectedDraftRevision": 1, "expectedCurrentConfirmedReportId": None},
        headers={"Idempotency-Key": str(uuid4())},
    ).json()["summary"]["id"]
    return http, base, confirmed_id


def test_export_confirmed_authorization_cross_case_and_revocation(
    report_db, report_case, auth_config, auth_clock, monkeypatch, confirmed_export
):
    http, base, confirmed_id = confirmed_export
    case, owner, doctor = report_case
    with report_db.begin() as connection:
        staff_id = insert_user(connection, role=Role.STAFF)
        member_doctor_id = insert_user(connection, role=Role.DOCTOR)
        outsider_doctor_id = insert_user(connection, role=Role.DOCTOR)
        admin_id = insert_user(connection, role=Role.ADMIN)
        other_case = insert_case(connection, owner=outsider_doctor_id)
        connection.execute(
            MedicalCaseMember.__table__.insert().values(
                [
                    {
                        "case_id": case,
                        "user_id": staff_id,
                        "granted_by_user_id": owner,
                        "granted_at": auth_clock(),
                    },
                    {
                        "case_id": case,
                        "user_id": member_doctor_id,
                        "granted_by_user_id": owner,
                        "granted_at": auth_clock(),
                    },
                ]
            )
        )

    staff = _request(report_db, auth_config, auth_clock, staff_id)
    member_doc = _request(report_db, auth_config, auth_clock, member_doctor_id)
    outsider_doc = _request(report_db, auth_config, auth_clock, outsider_doctor_id)
    admin = _request(report_db, auth_config, auth_clock, admin_id)

    export_url = f"{base}/confirmed/{confirmed_id}/export/pdf"
    assert http.request("GET", export_url, access=staff.token).status_code == 403
    assert http.request("GET", export_url, access=admin.token).status_code == 404
    assert http.request("GET", export_url, access=outsider_doc.token).status_code == 404
    assert (
        http.request(
            "GET",
            f"/api/medical-record/cases/{other_case}/doctor-reports/confirmed/{confirmed_id}/export/pdf",
            access=outsider_doc.token,
        ).status_code
        == 404
    )
    assert (
        http.request(
            "GET",
            f"{base}/confirmed/{uuid4()}/export/pdf",
            access=doctor.token,
        ).status_code
        == 404
    )
    assert (
        http.request(
            "GET",
            f"{base}/confirmed/{confirmed_id}/export/xml",
            access=doctor.token,
        ).status_code
        == 422
    )

    # Member doctor can export before revocation, then is denied after revocation.
    assert http.request("GET", export_url, access=member_doc.token).status_code == 200
    original_projection = report_service._export_projection
    reads = 0

    def changed_projection(*args):
        nonlocal reads
        reads += 1
        projection = original_projection(*args)
        if reads == 2:
            return projection.model_copy(update={"sourceFingerprint": "a" * 64})
        return projection

    with monkeypatch.context() as patch:
        patch.setattr(report_service, "_export_projection", changed_projection)
        conflict = http.request("GET", export_url, access=member_doc.token)
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "CONFIRMED_EXPORT_CHANGED"
    with report_db.begin() as connection:
        connection.execute(
            MedicalCaseMember.__table__.delete().where(
                MedicalCaseMember.__table__.c.case_id == case,
                MedicalCaseMember.__table__.c.user_id == member_doctor_id,
            )
        )
    assert http.request("GET", export_url, access=member_doc.token).status_code == 404


@pytest.mark.parametrize(
    ("failure", "expected_phases"),
    [
        ("initial_projection", ["initial_projection"]),
        ("final_projection", ["initial_projection", "render", "final_projection"]),
        ("renderer_validation", ["initial_projection", "render"]),
        ("renderer_error", ["initial_projection", "render"]),
    ],
)
def test_export_confirmed_failures_are_sanitized_and_unaudited(
    report_db, report_case, confirmed_export, monkeypatch, failure, expected_phases
):
    http, base, confirmed_id = confirmed_export
    case, _, doctor = report_case
    export_url = f"{base}/confirmed/{confirmed_id}/export/pdf"
    internal_detail = "synthetic internal clinical content"
    original_projection = report_service._export_projection
    original_render = report_service.DEFAULT_CONFIRMED_REPORT_RENDERER.render
    phases = []

    def build_projection(*args):
        phase = "final_projection" if phases else "initial_projection"
        phases.append(phase)
        if failure == phase:
            DoctorContent.model_validate({"edits": internal_detail})
        return original_projection(*args)

    def render(*args):
        if failure == "renderer_error":
            phases.append("render")
            raise ReportExportError(internal_detail)
        if failure == "renderer_validation":
            phases.append("render")
            DoctorContent.model_validate({"edits": internal_detail})
        data = original_render(*args)
        phases.append("render")
        return data

    audit = AuditLog.__table__

    def export_audits():
        with report_db.connect() as connection:
            return (
                connection.execute(
                    select(audit.c.id).where(
                        audit.c.case_id == case,
                        audit.c.action == "DOCTOR_REPORT_EXPORTED",
                        audit.c.outcome == "SUCCESS",
                    )
                )
                .scalars()
                .all()
            )

    before = export_audits()
    monkeypatch.setattr(report_service, "_export_projection", build_projection)
    monkeypatch.setattr(
        report_service,
        "DEFAULT_CONFIRMED_REPORT_RENDERER",
        SimpleNamespace(render=render),
    )
    response = http.request("GET", export_url, access=doctor.token)
    assert phases == expected_phases
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["code"] == "REPORT_EXPORT_FAILED"
    assert internal_detail not in response.text
    assert export_audits() == before
