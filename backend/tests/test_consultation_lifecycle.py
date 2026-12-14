import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import jwt
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError

from app.db.consultation_models import Consultation
from app.db.medical_record_models import MedicalCase, MedicalCaseMember
from app.main import create_app
from app.modules.audit.service import AuditWriteError
from app.modules.consultations import service as consultation_service
from app.modules.consultations import zoom_service
from app.modules.consultations.zoom_adapter import ZoomZak
from app.modules.consultations.zoom_oauth import CALLBACK_PATH, ZoomAdapter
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
from tests.test_medical_record_schema import insert_user
from tests.test_report_contract import _request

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


def test_lifecycle_race_replay_and_pinned_report(
    report_db, report_case, auth_config, auth_clock, monkeypatch
):
    case, owner, doctor = report_case
    app = create_app(enable_auth=True)
    app.state.database_engine = report_db
    app.state.auth_config = auth_config
    app.state.auth_clock = auth_clock
    http = AuthHTTP(app, auth_config.origin)
    base = f"/api/medical-record/cases/{case}"

    def request(method, path, body=None, *, key=None):
        return http.request(
            method,
            base + path,
            access=doctor.token,
            json=body,
            headers={"Idempotency-Key": key or str(uuid4())},
        )

    def dashboard():
        return http.request(
            "GET", "/api/medical-record/cases/summary", access=doctor.token
        ).json()

    def latest():
        return http.request(
            "GET", "/api/medical-record/cases", access=doctor.token
        ).json()["items"][0]

    source = request("GET", "/reports").json()["readiness"]["sourceToken"]
    ai = request(
        "POST", "/reports", {"sourceToken": source, "expectedCurrentReportId": None}
    )
    assert ai.status_code == 201
    assert dashboard()["pending_confirmation_cases"] == 1
    draft = f"/doctor-reports/ai/{ai.json()['report']['id']}/draft"
    assert (
        request(
            "PUT",
            draft,
            {"expectedRevision": 0, "content": {"edits": [], "notes": None}},
        ).status_code
        == 200
    )
    confirmed = request(
        "POST",
        draft + "/confirm",
        {"expectedDraftRevision": 1, "expectedCurrentConfirmedReportId": None},
    )
    assert confirmed.status_code == 201
    assert dashboard()["pending_confirmation_cases"] == 0
    assert latest()["has_confirmed_report"]
    report = confirmed.json()["summary"]["id"]
    keys = [str(uuid4()), str(uuid4())]

    def create(key):
        return request("POST", "/consultations", {"confirmedReportId": report}, key=key)

    with ThreadPoolExecutor(2) as executor:
        results = list(executor.map(create, keys))
    assert sorted(response.status_code for response in results) == [201, 409]
    winner = next(
        i for i, response in enumerate(results) if response.status_code == 201
    )
    consultation = results[winner].json()["summary"]["id"]
    assert create(keys[winner]).json()["summary"]["id"] == consultation
    assert latest()["active_consultation_state"] == "PREPARING"
    assert dashboard()["active_consultation_cases"] == 1
    path = "/consultations/" + consultation
    assert (
        request("POST", path + "/start", {"expectedRevision": 1}).json()["code"]
        == "ZOOM_MEETING_NOT_READY"
    )
    assert (
        request(
            "PUT",
            draft,
            {"expectedRevision": 1, "content": {"edits": [], "notes": "Revised"}},
        ).status_code
        == 200
    )
    newer = request(
        "POST",
        draft + "/confirm",
        {"expectedDraftRevision": 2, "expectedCurrentConfirmedReportId": report},
    )
    assert newer.status_code == 201
    assert request("GET", path).json()["confirmedReport"]["id"] == report
    assert (
        request("POST", path + "/start", {"expectedRevision": 1}).json()["code"]
        == "CONFIRMED_CURRENT_CHANGED"
    )
    report = newer.json()["summary"]["id"]
    monkeypatch.setenv(
        "ZOOM_ROOM_REGISTRY_JSON",
        json.dumps(
            {
                "test-room": {
                    "doctorId": str(owner),
                    "meetingNumber": "123456789",
                    "hostUserId": "synthetic",
                    "accountId": "synthetic",
                    "passcode": "synthetic",
                }
            }
        ),
    )
    prepared = request(
        "PUT",
        path + "/preparation",
        {
            "confirmedReportId": report,
            "expectedRevision": 1,
            "meetingKey": "test-room",
        },
    )
    assert prepared.status_code == 200
    with ThreadPoolExecutor(2) as executor:
        starts = list(
            executor.map(
                lambda _: request("POST", path + "/start", {"expectedRevision": 2}),
                range(2),
            )
        )
    assert sorted(response.status_code for response in starts) == [200, 409]
    started = next(response for response in starts if response.status_code == 200)
    assert started.json()["summary"]["state"] == "IN_PROGRESS"
    assert latest()["active_consultation_state"] == "IN_PROGRESS"

    monkeypatch.setenv(
        "ZOOM_OAUTH_REDIRECT_URI", "https://telemedicine.example" + CALLBACK_PATH
    )
    monkeypatch.setenv("ZOOM_OAUTH_CLIENT_ID", "synthetic-oauth")
    monkeypatch.setenv("ZOOM_OAUTH_CLIENT_SECRET", "synthetic-oauth-secret")
    monkeypatch.setenv("ZOOM_SDK_CLIENT_ID", "synthetic-sdk")
    sdk_secret = "synthetic-sdk-key-for-testing-only"
    monkeypatch.setenv("ZOOM_SDK_CLIENT_SECRET", sdk_secret)
    calls = []
    identity = {"id": "wrong", "account_id": "synthetic"}

    def provider(req):
        calls.append(req.url.path)
        if req.url.path == "/oauth/token":
            return httpx.Response(
                200,
                json={
                    "access_token": "synthetic-access",
                    "expires_in": 3600,
                    "scope": "user:read:user user:read:zak",
                },
            )
        if req.url.path == "/v2/users/me":
            return httpx.Response(200, json=identity)
        assert req.url.path == "/v2/users/me/zak"
        return httpx.Response(200, json={"token": "synthetic-zak"})

    monkeypatch.setattr(
        zoom_service, "adapter", ZoomAdapter(httpx.MockTransport(provider))
    )

    def consent():
        response = request("POST", path + "/zoom-authorization")
        assert response.status_code == 200
        assert "HttpOnly" in response.headers["set-cookie"]
        assert "Secure" in response.headers["set-cookie"]
        state = parse_qs(urlsplit(response.json()["authorizationUrl"]).query)["state"][
            0
        ]
        return state, response.cookies[zoom_service.COOKIE]

    def callback(state, cookie):
        return http.request(
            "GET",
            CALLBACK_PATH,
            params={"state": state, "code": "synthetic-code"},
            headers={"Cookie": f"{zoom_service.COOKIE}={cookie}"},
            follow_redirects=False,
        )

    assert (
        request("POST", path + "/join-config", {"mode": "EMBEDDED"}).json()["code"]
        == "ZOOM_HOST_AUTH_REQUIRED"
    )
    state, cookie = consent()
    assert callback(state, "wrong-cookie").status_code == 400
    assert callback(state, cookie).status_code == 403
    assert "/v2/users/me/zak" not in calls
    identity["id"] = "synthetic"
    state, cookie = consent()
    redirected = callback(state, cookie)
    assert redirected.status_code == 303
    assert (
        redirected.headers["location"]
        == f"/medical-record/cases/{case}?tab=consultation"
    )
    assert callback(state, cookie).status_code == 400
    host = request("POST", path + "/join-config", {"mode": "EMBEDDED"})
    assert host.status_code == 200
    assert host.json()["zak"] == "synthetic-zak"
    assert (
        jwt.decode(host.json()["signature"], sdk_secret, algorithms=["HS256"])["role"]
        == 1
    )

    with report_db.begin() as connection:
        member_id = insert_user(connection)
        staff_id = insert_user(connection, role="STAFF")
        connection.execute(
            MedicalCaseMember.__table__.insert(),
            [
                dict(
                    case_id=case,
                    user_id=user,
                    granted_by_user_id=owner,
                    granted_at=auth_clock(),
                )
                for user in (member_id, staff_id)
            ],
        )
    member = _request(report_db, auth_config, auth_clock, member_id)
    cases = MedicalCase.__table__
    with report_db.begin() as connection:
        connection.execute(
            cases.update()
            .where(cases.c.id == case)
            .values(responsible_doctor_id=member_id)
        )
    frozen = http.request("GET", base + path, access=member.token)
    assert frozen.json()["hostDoctorId"] == str(owner)
    assert frozen.json()["canManage"] is False
    assert (
        http.request(
            "PUT",
            base + path + "/outcome",
            access=member.token,
            json={"expectedRevision": 3, "notes": None, "result": None},
            headers={"Idempotency-Key": str(uuid4())},
        ).status_code
        == 403
    )
    with report_db.begin() as connection:
        connection.execute(
            cases.update().where(cases.c.id == case).values(responsible_doctor_id=owner)
        )
    joined = http.request(
        "POST",
        base + path + "/join-config",
        access=member.token,
        json={"mode": "EMBEDDED"},
    )
    assert joined.status_code == 200
    assert "zak" not in joined.json()
    staff = _request(report_db, auth_config, auth_clock, staff_id)
    staff_view = http.request("GET", base + path, access=staff.token)
    assert staff_view.status_code == 200
    assert set(staff_view.json()) == {"summary"}
    assert (
        http.request(
            "POST",
            base + path + "/join-config",
            access=staff.token,
            json={"mode": "LINK"},
        ).status_code
        == 403
    )
    with report_db.begin() as connection:
        members = MedicalCaseMember.__table__
        connection.execute(
            members.delete().where(
                members.c.case_id == case, members.c.user_id == member_id
            )
        )
    assert (
        http.request(
            "POST",
            base + path + "/join-config",
            access=member.token,
            json={"mode": "LINK"},
        ).status_code
        == 404
    )
    with zoom_service._lock:
        for key, grant in list(zoom_service._grants.items()):
            if str(key[2]) == str(case):
                zoom_service._grants[key] = ZoomZak(
                    grant.value, datetime.now(UTC) - timedelta(seconds=1)
                )
    assert (
        request("POST", path + "/join-config", {"mode": "EMBEDDED"}).json()["code"]
        == "ZOOM_HOST_AUTH_REQUIRED"
    )
    assert (
        jwt.decode(joined.json()["signature"], sdk_secret, algorithms=["HS256"])["role"]
        == 0
    )
    assert (
        request("POST", path + "/join-config", {"mode": "LINK"}).json()["url"]
        == "https://zoom.us/j/123456789"
    )
    assert (
        request(
            "PUT",
            path + "/preparation",
            {
                "confirmedReportId": report,
                "expectedRevision": 3,
            },
        ).status_code
        == 409
    )
    saved = request(
        "PUT",
        path + "/outcome",
        {"expectedRevision": 3, "notes": "Synthetic", "result": None},
    )
    assert saved.status_code == 200

    def reject_audit(*args, **kwargs):
        raise AuditWriteError()

    complete_payload = {"expectedRevision": 4, "notes": None, "result": "Reviewed"}
    with monkeypatch.context() as patch:
        patch.setattr(consultation_service, "write_audit", reject_audit)
        assert request("POST", path + "/complete", complete_payload).status_code == 503
    snapshot = request("GET", path).json()
    assert snapshot["summary"]["state"] == "IN_PROGRESS"
    assert snapshot["revision"] == 4
    assert snapshot["outcome"]["result"] is None
    assert (
        request(
            "POST",
            path + "/complete",
            {"expectedRevision": 4, "notes": None, "result": " "},
        ).status_code
        == 422
    )
    key = str(uuid4())

    def lose_ack(connection):
        if (
            connection.scalar(
                select(Consultation.state).where(Consultation.case_id == case)
            )
            == "COMPLETED"
        ):
            connection.connection.driver_connection.commit()
            raise OperationalError(None, None, RuntimeError("synthetic lost ACK"))

    event.listen(report_db, "commit", lose_ack)
    try:
        assert (
            request("POST", path + "/complete", complete_payload, key=key).status_code
            == 503
        )
    finally:
        event.remove(report_db, "commit", lose_ack)
    completed = request("POST", path + "/complete", complete_payload, key=key)
    assert completed.status_code == 200
    assert completed.json()["summary"]["state"] == "COMPLETED"
    assert dashboard()["completed_consultation_cases"] == 1
    assert dashboard()["active_consultation_cases"] == 0
    assert completed.json()["confirmedReport"]["id"] == report
    assert completed.json()["outcome"]["result"] == "Reviewed"
