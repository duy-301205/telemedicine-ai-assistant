from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier

import pytest
from pypdf import PdfReader
from sqlalchemy import select

from app.db.auth_models import AuditLog, User
from app.db.medical_record_models import MedicalCaseMember
from app.main import create_app
from app.modules.reports import service
from app.modules.reports.export import DEFAULT_REPORT_RENDERER, ReportExportError
from app.modules.reports.schemas import ReportDocument
from tests.auth_fixtures import AuthHTTP
from tests.test_medical_record_schema import insert_case, insert_user
from tests.test_report_contract import _request
from tests.test_report_sources import _xray
from tests.test_report_transactions import (
    _request_body,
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


@pytest.fixture
def export_context(report_db, report_case, auth_config, auth_clock):
    app = create_app(enable_auth=True)
    app.state.database_engine = report_db
    app.state.auth_config = auth_config
    app.state.auth_clock = auth_clock
    case, owner, auth = report_case
    detail, _ = service.generate(auth, case, _request_body(service, auth, case))
    base = f"/api/medical-record/cases/{case}/reports"
    path = f"{base}/{detail.report.id}/export"
    return AuthHTTP(app, auth_config.origin), case, owner, auth, detail, path


def test_export_pdf_json_headers_content_and_audit(report_db, export_context):
    http, case, owner, auth, detail, path = export_context
    response = http.request("GET", path + "/json", access=auth.token)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert ReportDocument.model_validate_json(response.content) == detail.report
    assert "Dữ kiện" in response.content.decode("utf-8")
    pdf = http.request("GET", path + "/pdf", access=auth.token)
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    text = " ".join(
        page.extract_text() for page in PdfReader(BytesIO(pdf.content)).pages
    )
    assert "Dữ kiện" in text and "Mock AI" in text
    for result, format in [(response, "json"), (pdf, "pdf")]:
        assert result.headers["cache-control"] == "no-store"
        assert (
            result.headers["content-disposition"]
            == f'attachment; filename="report-{detail.report.id}.{format}"'
        )
    with report_db.connect() as connection:
        entries = connection.execute(
            select(
                AuditLog.case_id, AuditLog.report_version_id, AuditLog.actor_user_id
            ).where(AuditLog.action == "REPORT_EXPORT", AuditLog.outcome == "SUCCESS")
        ).all()
    assert entries == [(case, detail.report.id, owner)] * 2


def _member(report_db, case, owner, role, auth_clock, auth_config, *, grant=True):
    with report_db.begin() as connection:
        user = insert_user(connection, role=role)
        if grant:
            connection.execute(
                MedicalCaseMember.__table__.insert().values(
                    case_id=case,
                    user_id=user,
                    granted_by_user_id=owner,
                    granted_at=auth_clock(),
                )
            )
    return user, _request(report_db, auth_config, auth_clock, user)


def test_export_denials_and_invalid_format(
    report_db, export_context, auth_clock, auth_config
):
    http, case, owner, auth, detail, path = export_context
    _, staff = _member(report_db, case, owner, "STAFF", auth_clock, auth_config)
    _, admin = _member(
        report_db, case, owner, "ADMIN", auth_clock, auth_config, grant=False
    )
    _, outsider = _member(
        report_db, case, owner, "DOCTOR", auth_clock, auth_config, grant=False
    )
    with report_db.begin() as connection:
        other_case = insert_case(connection, owner=owner)
    cross_path = path.replace(str(case), str(other_case))
    for response, status, code in [
        (http.request("GET", path + "/json", access=staff.token), 403, "ACCESS_DENIED"),
        (http.request("GET", path + "/json", access=admin.token), 404, "NOT_FOUND"),
        (http.request("GET", path + "/json", access=outsider.token), 404, "NOT_FOUND"),
        (
            http.request("GET", cross_path + "/json", access=auth.token),
            404,
            "NOT_FOUND",
        ),
        (
            http.request("GET", path + "/xml", access=auth.token),
            422,
            "VALIDATION_ERROR",
        ),
        (http.request("GET", path + "/json"), 401, "AUTHENTICATION_REQUIRED"),
    ]:
        assert response.status_code == status and response.json()["code"] == code
        assert "content-disposition" not in response.headers
        assert response.headers["cache-control"] == "no-store"
    user, locked = _member(report_db, case, owner, "DOCTOR", auth_clock, auth_config)
    with report_db.begin() as connection:
        connection.execute(
            User.__table__.update().where(User.id == user).values(status="LOCKED")
        )
    assert http.request("GET", path + "/json", access=locked.token).status_code == 401


class HookRenderer:
    def __init__(self, hook):
        self.hook = hook

    def render(self, projection, format):
        self.hook()
        return DEFAULT_REPORT_RENDERER.render(projection, format)


def test_revocation_during_render_prevents_download(
    report_db,
    export_context,
    auth_clock,
    auth_config,
    monkeypatch,
):
    http, case, owner, _, _, path = export_context
    user, member = _member(report_db, case, owner, "DOCTOR", auth_clock, auth_config)
    ready, resume = Barrier(2, timeout=12), Barrier(2, timeout=12)

    def block():
        ready.wait()
        resume.wait()

    monkeypatch.setattr(service, "DEFAULT_REPORT_RENDERER", HookRenderer(block))
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(http.request, "GET", path + "/json", access=member.token)
        ready.wait()
        with report_db.begin() as connection:
            connection.execute(
                MedicalCaseMember.__table__.delete().where(
                    MedicalCaseMember.user_id == user,
                    MedicalCaseMember.case_id == case,
                )
            )
        resume.wait()
        denied = pending.result(timeout=20)
    assert denied.status_code == 404 and denied.json()["code"] == "NOT_FOUND"
    assert "content-disposition" not in denied.headers
    with report_db.connect() as connection:
        assert (
            connection.scalar(
                select(AuditLog.id).where(
                    AuditLog.action == "REPORT_EXPORT",
                    AuditLog.outcome == "SUCCESS",
                )
            )
            is None
        )


def test_historical_report_stays_selected_during_regeneration(
    report_db,
    export_context,
    monkeypatch,
):
    http, case, owner, auth, first, path = export_context

    def regenerate():
        with report_db.begin() as connection:
            _xray(connection, case, owner, "valid")
        new, created = service.generate(auth, case, _request_body(service, auth, case))
        assert created and new.report.id != first.report.id

    monkeypatch.setattr(service, "DEFAULT_REPORT_RENDERER", HookRenderer(regenerate))
    response = http.request("GET", path + "/json", access=auth.token)
    assert response.status_code == 200
    assert response.json()["id"] == str(first.report.id)
    assert response.json()["version"] == 1
    assert all(
        ev["availability"] == "unavailable" for ev in response.json()["evidence"]
    )
    assert service.get_version(auth, case, first.report.id).stale


def test_changed_evidence_projection_discards_rendered_export(
    export_context, monkeypatch
):
    http, _, _, auth, _, path = export_context
    monkeypatch.setattr(service, "_available", lambda *_: True)

    def remove_content():
        monkeypatch.setattr(service, "_available", lambda *_: False)

    monkeypatch.setattr(
        service, "DEFAULT_REPORT_RENDERER", HookRenderer(remove_content)
    )
    result = http.request("GET", path + "/json", access=auth.token)
    assert (
        result.status_code == 409 and result.json()["code"] == "REPORT_EXPORT_CHANGED"
    )
    assert "content-disposition" not in result.headers


def test_export_renderer_and_audit_failures_never_return_attachment(
    export_context, monkeypatch
):
    from app.modules.audit.service import AuditWriteError

    http, _, _, auth, _, path = export_context

    def fail_render():
        raise ReportExportError("private bytes")

    with monkeypatch.context() as patch:
        patch.setattr(service, "DEFAULT_REPORT_RENDERER", HookRenderer(fail_render))
        response = http.request("GET", path + "/pdf", access=auth.token)
        assert (
            response.status_code == 503
            and response.json()["code"] == "REPORT_EXPORT_FAILED"
        )
        assert (
            "private bytes" not in response.text
            and "content-disposition" not in response.headers
        )

    def reject_audit(*args, **kwargs):
        raise AuditWriteError()

    monkeypatch.setattr(service, "write_audit", reject_audit)
    response = http.request("GET", path + "/json", access=auth.token)
    assert (
        response.status_code == 503 and response.json()["code"] == "SERVICE_UNAVAILABLE"
    )
    assert "content-disposition" not in response.headers


def test_missing_xray_bytes_are_unavailable_in_historical_export(
    report_db, export_context
):
    http, case, owner, auth, _, path = export_context
    with report_db.begin() as connection:
        image_id, attempt_id = _xray(connection, case, owner, "valid")
    second, _ = service.generate(auth, case, _request_body(service, auth, case))
    from app.db.medical_record_models import MedicalExtraction

    with report_db.begin() as connection:
        connection.execute(
            MedicalExtraction.__table__.update().values(updated_at=auth.service.clock())
        )
    service.generate(auth, case, _request_body(service, auth, case))
    archived = path.replace(path.split("/")[-2], str(second.report.id))
    result = http.request("GET", archived + "/json", access=auth.token)
    assert result.status_code == 200 and result.json()["version"] == 2
    xray = [item for item in result.json()["evidence"] if item["kind"] == "xray"]
    assert len(xray) == 3
    assert all(
        item["availability"] == "unavailable"
        and item["xray"]["imageId"] == str(image_id)
        and item["xray"]["attemptId"] == str(attempt_id)
        for item in xray
    )


def test_export_never_releases_bytes_when_commit_ack_is_lost(report_db, export_context):
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError

    http, _, _, auth, _, path = export_context

    def lose_ack(connection):
        if connection.scalar(
            select(AuditLog.id).where(AuditLog.action == "REPORT_EXPORT")
        ):
            connection.connection.driver_connection.commit()
            raise OperationalError(None, None, RuntimeError("synthetic lost ACK"))

    event.listen(report_db, "commit", lose_ack)
    try:
        response = http.request("GET", path + "/json", access=auth.token)
    finally:
        event.remove(report_db, "commit", lose_ack)
    assert response.status_code == 503
    assert response.json()["code"] == "SERVICE_UNAVAILABLE"
    assert "content-disposition" not in response.headers
    with report_db.connect() as connection:
        assert (
            connection.scalar(
                select(AuditLog.outcome).where(AuditLog.action == "REPORT_EXPORT")
            )
            == "SUCCESS"
        )
