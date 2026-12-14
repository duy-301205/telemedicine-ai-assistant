"""T011: MockZoomAdapter, mode isolation, and OAuth/ZAK security tests."""

import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import jwt
import pytest
from pydantic import SecretStr
from sqlalchemy import event, select
from starlette.exceptions import HTTPException

from app.db.auth_models import AuditLog, User
from app.db.consultation_models import Consultation, ConsultationMeeting
from app.db.medical_record_models import MedicalCaseMember
from app.main import create_app
from app.modules.authorization.dependencies import Role
from app.modules.consultations import zoom_service
from app.modules.consultations.mock_zoom_adapter import MockZoomAdapter
from app.modules.consultations.zoom_oauth import (
    CALLBACK_PATH,
    ZoomAdapter,
    callback_uri,
    zoom_adapter_mode,
)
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


def _setup_in_progress_consultation(
    report_db,
    report_case,
    auth_config,
    auth_clock,
    monkeypatch,
    *,
    extra_rooms: dict | None = None,
):
    case, owner, doctor = report_case
    rooms = {
        "room-a": {
            "doctorId": str(owner),
            "meetingNumber": "123456789",
            "accountId": "zoom-acc-1",
            "hostUserId": "zoom-host-1",
            "passcode": "secret-pass-1",
        }
    }
    if extra_rooms:
        rooms.update(extra_rooms)
    monkeypatch.setenv("ZOOM_ROOM_REGISTRY_JSON", json.dumps(rooms))
    monkeypatch.setenv("ZOOM_ADAPTER_MODE", "mock")
    monkeypatch.setenv(
        "ZOOM_OAUTH_REDIRECT_URI",
        f"https://telemedicine.example{CALLBACK_PATH}",
    )

    app = create_app(enable_auth=True)
    app.state.database_engine = report_db
    app.state.auth_config = auth_config
    app.state.auth_clock = auth_clock
    http = AuthHTTP(app, auth_config.origin)
    base = f"/api/medical-record/cases/{case}"

    def req(method, path, body=None, *, access=doctor.token):
        return http.request(
            method,
            base + path,
            access=access,
            json=body,
            headers={"Idempotency-Key": str(uuid4())},
        )

    source = req("GET", "/reports").json()["readiness"]["sourceToken"]
    ai = req(
        "POST", "/reports", {"sourceToken": source, "expectedCurrentReportId": None}
    )
    assert ai.status_code == 201
    draft_path = f"/doctor-reports/ai/{ai.json()['report']['id']}/draft"
    assert (
        req(
            "PUT",
            draft_path,
            {"expectedRevision": 0, "content": {"edits": [], "notes": "OK"}},
        ).status_code
        == 200
    )
    confirmed = req(
        "POST",
        draft_path + "/confirm",
        {"expectedDraftRevision": 1, "expectedCurrentConfirmedReportId": None},
    )
    assert confirmed.status_code == 201
    confirmed_id = confirmed.json()["summary"]["id"]

    created = req("POST", "/consultations", {"confirmedReportId": confirmed_id})
    assert created.status_code == 201
    consultation_id = created.json()["summary"]["id"]

    prep = req(
        "PUT",
        f"/consultations/{consultation_id}/preparation",
        {
            "expectedRevision": 1,
            "confirmedReportId": confirmed_id,
            "meetingKey": "room-a",
        },
    )
    assert prep.status_code == 200
    started = req(
        "POST", f"/consultations/{consultation_id}/start", {"expectedRevision": 2}
    )
    assert started.status_code == 200
    return app, http, case, owner, doctor, consultation_id


def test_mock_zoom_adapter_and_mode_isolation(monkeypatch):
    def fail_network(*args, **kwargs):
        raise AssertionError("Network call attempted in mock mode")

    monkeypatch.setattr(httpx.Client, "__init__", fail_network)
    monkeypatch.delenv("ZOOM_OAUTH_CLIENT_ID", raising=False)
    monkeypatch.delenv("ZOOM_OAUTH_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("ZOOM_SDK_CLIENT_ID", raising=False)
    monkeypatch.delenv("ZOOM_SDK_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("ZOOM_ADAPTER_MODE", raising=False)

    assert zoom_adapter_mode() == "live"
    assert isinstance(zoom_service._adapter(), ZoomAdapter)

    # Live mode fails closed without credentials — never falls back to MockZoomAdapter.
    with pytest.raises(HTTPException) as missing_live_creds:
        zoom_service._adapter().authorization_url(
            state="s", redirect_uri=f"https://telemedicine.example{CALLBACK_PATH}"
        )
    assert missing_live_creds.value.status_code == 503

    monkeypatch.setenv("ZOOM_ADAPTER_MODE", "invalid-mode")
    with pytest.raises(HTTPException) as bad_mode:
        zoom_adapter_mode()
    assert bad_mode.value.status_code == 503

    # Live mode strictly rejects http:// even if AUTH_ALLOW_HTTP_LOOPBACK=1.
    monkeypatch.setenv("ZOOM_ADAPTER_MODE", "live")
    monkeypatch.setenv("AUTH_ALLOW_HTTP_LOOPBACK", "1")
    monkeypatch.setenv(
        "ZOOM_OAUTH_REDIRECT_URI", f"http://127.0.0.1:5173{CALLBACK_PATH}"
    )
    with pytest.raises(HTTPException) as live_http:
        callback_uri()
    assert live_http.value.status_code == 503

    # Mock mode allows loopback http:// when AUTH_ALLOW_HTTP_LOOPBACK=1, and rejects non-loopback http://.
    monkeypatch.setenv("ZOOM_ADAPTER_MODE", "mock")
    assert callback_uri() == f"http://127.0.0.1:5173{CALLBACK_PATH}"
    monkeypatch.setenv("ZOOM_OAUTH_REDIRECT_URI", f"http://evil.example{CALLBACK_PATH}")
    with pytest.raises(HTTPException):
        callback_uri()

    # MockZoomAdapter implements all ZoomAdapterProtocol methods deterministically with zero network.
    mock = MockZoomAdapter()
    for method in (
        "authorization_url",
        "exchange_authorization_code",
        "get_identity",
        "get_zak",
        "sign_host_meeting_sdk",
        "sign_participant_meeting_sdk",
        "meeting_link",
    ):
        assert callable(getattr(mock, method))
    url = mock.authorization_url(
        state="state-1", redirect_uri=f"https://telemedicine.example{CALLBACK_PATH}"
    )
    assert url.startswith("https://zoom.us/oauth/authorize?")
    assert "client_id=mock-zoom-oauth-client" in url
    token = mock.exchange_authorization_code(
        code=SecretStr("code-1"),
        redirect_uri=f"https://telemedicine.example{CALLBACK_PATH}",
    )
    assert {"user:read:user", "user:read:zak"}.issubset(token.scopes)
    identity = mock.get_identity(access_token=token.access_token)
    assert (identity.user_id, identity.account_id) == ("zoom-host-1", "zoom-acc-1")
    zak = mock.get_zak(access_token=token.access_token)
    assert zak.value.get_secret_value().startswith("mock-zak-")
    expires = datetime.now(UTC) + timedelta(minutes=30)
    host_sig = mock.sign_host_meeting_sdk(
        meeting_number="123456789", zak=zak.value, expires_at=expires
    )
    part_sig = mock.sign_participant_meeting_sdk(
        meeting_number="123456789", expires_at=expires
    )
    assert (
        jwt.decode(
            host_sig.value.get_secret_value(),
            "mock-zoom-sdk-secret-do-not-use-in-live",
            algorithms=["HS256"],
        )["role"]
        == 1
    )
    assert (
        jwt.decode(
            part_sig.value.get_secret_value(),
            "mock-zoom-sdk-secret-do-not-use-in-live",
            algorithms=["HS256"],
        )["role"]
        == 0
    )
    link = mock.meeting_link(
        meeting_number="123456789", passcode=SecretStr("secret-pass")
    )
    assert link == "https://zoom.us/j/123456789"


def test_mock_mode_end_to_end_oauth_and_security_controls(
    report_db, report_case, auth_config, auth_clock, monkeypatch
):
    app, http, case, owner, doctor, consultation_id = _setup_in_progress_consultation(
        report_db, report_case, auth_config, auth_clock, monkeypatch
    )
    base = f"/api/medical-record/cases/{case}/consultations/{consultation_id}"

    # Client cannot choose role or meetingNumber on join-config.
    bad_join = http.request(
        "POST",
        base + "/join-config",
        access=doctor.token,
        json={"mode": "EMBEDDED", "role": 1, "meetingNumber": "999999999"},
    )
    assert bad_join.status_code == 422

    # Begin OAuth in mock mode without monkeypatching zoom_service.adapter.
    started_oauth = http.request(
        "POST",
        base + "/zoom-authorization",
        access=doctor.token,
    )
    assert started_oauth.status_code == 200
    auth_url = started_oauth.json()["authorizationUrl"]
    assert auth_url.startswith("https://zoom.us/oauth/authorize?")
    assert "client_id=mock-zoom-oauth-client" in auth_url
    state = parse_qs(urlsplit(auth_url).query)["state"][0]
    cookie_value = started_oauth.cookies[zoom_service.COOKIE]
    assert cookie_value

    cb = http.request(
        "GET",
        CALLBACK_PATH,
        params={"state": state, "code": "synthetic-mock-code"},
        headers={"Cookie": f"{zoom_service.COOKIE}={cookie_value}"},
        follow_redirects=False,
    )
    assert cb.status_code == 303
    assert cb.headers["location"] == f"/medical-record/cases/{case}?tab=consultation"
    assert cb.headers["referrer-policy"] == "no-referrer"
    assert cb.headers["cache-control"] == "no-store"

    host_join = http.request(
        "POST", base + "/join-config", access=doctor.token, json={"mode": "EMBEDDED"}
    )
    assert host_join.status_code == 200
    assert host_join.headers["cache-control"] == "no-store"
    host_body = host_join.json()
    assert host_body["actorRole"] == "HOST"
    assert host_body["meetingNumber"] == "123456789"
    assert host_body["zak"].startswith("mock-zak-")

    # Role matrix & cross-case isolation on join-config and zoom-authorization.
    with report_db.begin() as connection:
        staff_id = insert_user(connection, role=Role.STAFF)
        member_doc_id = insert_user(connection, role=Role.DOCTOR)
        outsider_id = insert_user(connection, role=Role.DOCTOR)
        admin_id = insert_user(connection, role=Role.ADMIN)
        other_case = insert_case(connection, owner=outsider_id)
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
                        "user_id": member_doc_id,
                        "granted_by_user_id": owner,
                        "granted_at": auth_clock(),
                    },
                ]
            )
        )

    staff = _request(report_db, auth_config, auth_clock, staff_id)
    member_doc = _request(report_db, auth_config, auth_clock, member_doc_id)
    outsider = _request(report_db, auth_config, auth_clock, outsider_id)
    admin = _request(report_db, auth_config, auth_clock, admin_id)

    part_join = http.request(
        "POST",
        base + "/join-config",
        access=member_doc.token,
        json={"mode": "EMBEDDED"},
    )
    assert part_join.status_code == 200
    assert part_join.json()["actorRole"] == "PARTICIPANT"
    assert "zak" not in part_join.json()

    assert (
        http.request(
            "POST", base + "/join-config", access=staff.token, json={"mode": "EMBEDDED"}
        ).status_code
        == 403
    )
    assert (
        http.request(
            "POST", base + "/zoom-authorization", access=member_doc.token
        ).status_code
        == 403
    )
    assert (
        http.request(
            "POST", base + "/join-config", access=admin.token, json={"mode": "LINK"}
        ).status_code
        == 404
    )
    assert (
        http.request(
            "POST", base + "/join-config", access=outsider.token, json={"mode": "LINK"}
        ).status_code
        == 404
    )
    assert (
        http.request(
            "POST",
            f"/api/medical-record/cases/{other_case}/consultations/{consultation_id}/join-config",
            access=outsider.token,
            json={"mode": "LINK"},
        ).status_code
        == 404
    )

    # No secrets, ZAK, signature, or passcode persisted in consultation_meetings or audit_logs.
    with report_db.connect() as connection:
        meeting = (
            connection.execute(
                select(ConsultationMeeting).where(
                    ConsultationMeeting.consultation_id == consultation_id
                )
            )
            .mappings()
            .one()
        )
        assert "passcode" not in meeting
        audits = (
            connection.execute(select(AuditLog).where(AuditLog.case_id == case))
            .mappings()
            .all()
        )
        assert any(row["action"] == "CONSULTATION_JOIN_ALLOWED" for row in audits)
        for row in audits:
            assert (
                row["reason_code"] is None or "secret-pass-1" not in row["reason_code"]
            )


@pytest.mark.parametrize(
    "failure_mode",
    [
        "token_timeout",
        "token_malformed",
        "missing_scope",
        "expired_token",
        "mismatch_user",
        "mismatch_account",
        "identity_error",
        "zak_error",
    ],
)
def test_oauth_callback_provider_failures_and_identity_mismatch(
    report_db, report_case, auth_config, auth_clock, monkeypatch, failure_mode
):
    app, http, case, owner, doctor, consultation_id = _setup_in_progress_consultation(
        report_db, report_case, auth_config, auth_clock, monkeypatch
    )
    base = f"/api/medical-record/cases/{case}/consultations/{consultation_id}"
    mock = MockZoomAdapter(failure_mode=failure_mode)
    monkeypatch.setattr(zoom_service, "adapter", mock)

    started = http.request("POST", base + "/zoom-authorization", access=doctor.token)
    assert started.status_code == 200
    state = parse_qs(urlsplit(started.json()["authorizationUrl"]).query)["state"][0]
    cookie_value = started.cookies[zoom_service.COOKIE]

    cb = http.request(
        "GET",
        CALLBACK_PATH,
        params={"state": state, "code": "mock-code"},
        headers={"Cookie": f"{zoom_service.COOKIE}={cookie_value}"},
        follow_redirects=False,
    )
    expected_status = (
        403
        if failure_mode
        in {"missing_scope", "expired_token", "mismatch_user", "mismatch_account"}
        else 503
    )
    assert cb.status_code == expected_status
    if failure_mode in {"mismatch_user", "mismatch_account"}:
        assert "get_zak" not in mock.calls

    # Consultation state remains IN_PROGRESS and host still has no ZAK.
    state_resp = http.request("GET", base, access=doctor.token)
    assert state_resp.status_code == 200
    assert state_resp.json()["summary"]["state"] == "IN_PROGRESS"
    join_resp = http.request(
        "POST", base + "/join-config", access=doctor.token, json={"mode": "EMBEDDED"}
    )
    assert join_resp.status_code == 409
    assert join_resp.json()["code"] == "ZOOM_HOST_AUTH_REQUIRED"


def test_oauth_state_expiry_error_param_and_revocation_during_oauth(
    report_db, report_case, auth_config, auth_clock, monkeypatch
):
    app, http, case, owner, doctor, consultation_id = _setup_in_progress_consultation(
        report_db,
        report_case,
        auth_config,
        auth_clock,
        monkeypatch,
        extra_rooms={
            "room-b": {
                "doctorId": str(report_case[1]),
                "meetingNumber": "987654321",
                "accountId": "zoom-acc-1",
                "hostUserId": "zoom-host-1",
                "passcode": "secret-pass-2",
            }
        },
    )
    base = f"/api/medical-record/cases/{case}/consultations/{consultation_id}"

    # 1. Missing/invalid state & error=access_denied one-time consumption.
    assert (
        http.request(
            "GET",
            CALLBACK_PATH,
            params={"state": "unknown", "code": "c"},
            follow_redirects=False,
        ).status_code
        == 400
    )
    s1 = http.request("POST", base + "/zoom-authorization", access=doctor.token)
    assert s1.status_code == 200
    state1 = parse_qs(urlsplit(s1.json()["authorizationUrl"]).query)["state"][0]
    cookie1 = s1.cookies[zoom_service.COOKIE]
    denied = http.request(
        "GET",
        CALLBACK_PATH,
        params={"state": state1, "error": "access_denied"},
        headers={"Cookie": f"{zoom_service.COOKIE}={cookie1}"},
        follow_redirects=False,
    )
    assert denied.status_code == 303
    assert (
        http.request(
            "POST",
            base + "/join-config",
            access=doctor.token,
            json={"mode": "EMBEDDED"},
        ).json()["code"]
        == "ZOOM_HOST_AUTH_REQUIRED"
    )

    # 2. Expired pending OAuth state is rejected.
    s2 = http.request("POST", base + "/zoom-authorization", access=doctor.token)
    state2 = parse_qs(urlsplit(s2.json()["authorizationUrl"]).query)["state"][0]
    cookie2 = s2.cookies[zoom_service.COOKIE]
    with zoom_service._lock:
        old = zoom_service._pending[state2]
        zoom_service._pending[state2] = zoom_service.PendingConsent(
            old.auth,
            old.case_id,
            old.consultation_id,
            old.binding,
            old.cookie,
            old.redirect_uri,
            datetime.now(UTC) - timedelta(seconds=1),
        )
    assert (
        http.request(
            "GET",
            CALLBACK_PATH,
            params={"state": state2, "code": "c"},
            headers={"Cookie": f"{zoom_service.COOKIE}={cookie2}"},
            follow_redirects=False,
        ).status_code
        == 400
    )

    # 3. Account locked during OAuth callback rejects consent & stores no ZAK.
    s3 = http.request("POST", base + "/zoom-authorization", access=doctor.token)
    state3 = parse_qs(urlsplit(s3.json()["authorizationUrl"]).query)["state"][0]
    cookie3 = s3.cookies[zoom_service.COOKIE]
    with report_db.begin() as connection:
        connection.execute(
            User.__table__.update()
            .where(User.__table__.c.id == owner)
            .values(status="LOCKED")
        )
    assert (
        http.request(
            "GET",
            CALLBACK_PATH,
            params={"state": state3, "code": "c"},
            headers={"Cookie": f"{zoom_service.COOKIE}={cookie3}"},
            follow_redirects=False,
        ).status_code
        == 403
    )
    with report_db.begin() as connection:
        connection.execute(
            User.__table__.update()
            .where(User.__table__.c.id == owner)
            .values(status="ACTIVE")
        )

    # 4. Network/provider I/O executes outside DB transaction/locks (0 active DB connections).
    active_connections = 0
    observed_checked_out: list[int] = []

    def on_checkout(*_args):
        nonlocal active_connections
        active_connections += 1

    def on_checkin(*_args):
        nonlocal active_connections
        active_connections -= 1

    event.listen(report_db, "checkout", on_checkout)
    event.listen(report_db, "checkin", on_checkin)

    class PoolCheckingMock(MockZoomAdapter):
        def exchange_authorization_code(self, *, code: SecretStr, redirect_uri: str):
            observed_checked_out.append(active_connections)
            return super().exchange_authorization_code(
                code=code, redirect_uri=redirect_uri
            )

        def get_identity(self, *, access_token: SecretStr):
            observed_checked_out.append(active_connections)
            return super().get_identity(access_token=access_token)

        def get_zak(self, *, access_token: SecretStr):
            observed_checked_out.append(active_connections)
            return super().get_zak(access_token=access_token)

    monkeypatch.setattr(zoom_service, "adapter", PoolCheckingMock())
    try:
        s4 = http.request("POST", base + "/zoom-authorization", access=doctor.token)
        state4 = parse_qs(urlsplit(s4.json()["authorizationUrl"]).query)["state"][0]
        cookie4 = s4.cookies[zoom_service.COOKIE]
        assert (
            http.request(
                "GET",
                CALLBACK_PATH,
                params={"state": state4, "code": "c"},
                headers={"Cookie": f"{zoom_service.COOKIE}={cookie4}"},
                follow_redirects=False,
            ).status_code
            == 303
        )
        assert observed_checked_out == [0, 0, 0]
    finally:
        event.remove(report_db, "checkout", on_checkout)
        event.remove(report_db, "checkin", on_checkin)

    # 5. Changing binding_revision invalidates existing ZAK grant.
    with report_db.begin() as connection:
        connection.execute(
            ConsultationMeeting.__table__.update()
            .where(ConsultationMeeting.__table__.c.consultation_id == consultation_id)
            .values(binding_revision=99)
        )
    after_rebind = http.request(
        "POST", base + "/join-config", access=doctor.token, json={"mode": "EMBEDDED"}
    )
    assert after_rebind.status_code == 409
    assert after_rebind.json()["code"] == "ZOOM_HOST_AUTH_REQUIRED"


def test_join_denial_audit_is_scoped_and_survives_rollback(
    report_db, report_case, auth_config, auth_clock, monkeypatch
):
    _, http, case, owner, doctor, consultation_id = _setup_in_progress_consultation(
        report_db, report_case, auth_config, auth_clock, monkeypatch
    )
    path = (
        f"/api/medical-record/cases/{case}/consultations/{consultation_id}/join-config"
    )
    with report_db.begin() as connection:
        staff_id = insert_user(connection, role="STAFF")
        members = MedicalCaseMember.__table__
        connection.execute(
            members.insert().values(
                case_id=case,
                user_id=staff_id,
                granted_by_user_id=owner,
                granted_at=auth_clock(),
            )
        )
    staff = _request(report_db, auth_config, auth_clock, staff_id)

    def check(token, status, code, *, url=path):
        response = http.request("POST", url, access=token, json={"mode": "EMBEDDED"})
        assert (response.status_code, response.json()["code"]) == (status, code)

    check(staff.token, 403, "ACCESS_DENIED")
    check(doctor.token, 409, "ZOOM_HOST_AUTH_REQUIRED")
    check(doctor.token, 404, "NOT_FOUND", url=path.replace(str(case), str(uuid4())))
    consultations = Consultation.__table__
    meetings = ConsultationMeeting.__table__
    with report_db.begin() as connection:
        connection.execute(
            consultations.update()
            .where(consultations.c.id == consultation_id)
            .values(
                state="COMPLETED",
                completed_at=auth_clock(),
            )
        )
    check(doctor.token, 409, "CONSULTATION_STATE_CONFLICT")
    with report_db.begin() as connection:
        connection.execute(
            consultations.update()
            .where(consultations.c.id == consultation_id)
            .values(
                state="IN_PROGRESS",
                completed_at=None,
            )
        )
        connection.execute(
            meetings.delete().where(meetings.c.consultation_id == consultation_id)
        )
    check(doctor.token, 409, "ZOOM_MEETING_NOT_READY")

    audit = AuditLog.__table__
    with report_db.connect() as connection:
        rows = (
            connection.execute(
                select(audit).where(audit.c.action == "CONSULTATION_JOIN_DENIED")
            )
            .mappings()
            .all()
        )
    assert len(rows) == 4
    assert {(row["actor_user_id"], row["reason_code"]) for row in rows} == {
        (staff_id, "ACCESS_DENIED"),
        (owner, "ZOOM_HOST_AUTH_REQUIRED"),
        (owner, "CONSULTATION_STATE_CONFLICT"),
        (owner, "ZOOM_MEETING_NOT_READY"),
    }
    assert all(row["case_id"] == case and row["outcome"] == "DENIED" for row in rows)
    assert all(
        row["target_user_id"] is None and row["operator_ref"] is None for row in rows
    )
