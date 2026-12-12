from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.db.auth_models import AuditLog
from app.db.medical_record_models import MedicalCase, MedicalCaseMember, MedicalDocument
from app.modules.audit.service import AuditWriteError
from app.modules.cases import service
from tests.auth_fixtures import expect, simultaneous
from tests.test_case_authorization import (
    auth_clock,
    auth_config,
    auth_db_engine,
    auth_env,
    auth_production_http,
    auth_schema,
    medical_schema,
    setup,
)
from tests.test_consultation_models import consultation_schema, xray_schema
from tests.test_medical_record_schema import insert_user

__all__ = [
    "auth_clock",
    "auth_config",
    "auth_db_engine",
    "auth_env",
    "auth_production_http",
    "auth_schema",
    "medical_schema",
    "setup",
    "consultation_schema",
    "xray_schema",
]

_ROOT = "/api/medical-record"
_CASES = f"{_ROOT}/cases"


@pytest.fixture
def scenario(setup, auth_production_http):
    engine, _, session_for = setup
    auth_production_http.app.state.database_engine = engine
    with engine.begin() as connection:
        users = {
            key: insert_user(connection, role=role)
            for key, role in (
                ("owner", "DOCTOR"),
                ("doctor", "DOCTOR"),
                ("staff", "STAFF"),
                ("admin", "ADMIN"),
            )
        }
    tokens = {key: session_for(user)[0].token for key, user in users.items()}

    def send(actor, method, path, **kwargs):
        return auth_production_http.request(
            method, path, access=tokens.get(actor), **kwargs
        )

    def new_session(actor):
        tokens[actor] = session_for(users[actor])[0].token

    return engine, users, send, new_session


def _create(send, actor, doctor=None):
    response = expect(
        send(
            actor,
            "POST",
            _CASES,
            json={
                "responsible_doctor_id": str(doctor) if doctor else None,
            },
        ),
        201,
    )
    data = response.json()
    assert set(data) == {"id", "created_at", "case_code"}
    return data["id"], f"{_CASES}/{data['id']}"


def test_dashboard_role_scope_and_empty_cases(scenario, consultation_schema):
    _, users, send, _ = scenario
    path = f"{_CASES}/summary"
    expect(send(None, "GET", path), 401)
    expect(send("admin", "GET", path), 403, "ACCESS_DENIED")
    _create(send, "doctor")
    assert expect(send("staff", "GET", path), 200).json() == {
        "total_cases": 0,
        "active_consultation_cases": 0,
        "missing_document_cases": 0,
        "missing_xray_cases": 0,
    }
    _create(send, "owner")
    _create(send, "staff", users["owner"])
    assert expect(send("owner", "GET", path), 200).json() == {
        "total_cases": 2,
        "active_consultation_cases": 0,
        "responsible_cases": 2,
        "pending_confirmation_cases": 0,
        "completed_consultation_cases": 0,
    }
    assert expect(send("staff", "GET", path), 200).json() == {
        "total_cases": 1,
        "active_consultation_cases": 0,
        "missing_document_cases": 1,
        "missing_xray_cases": 1,
    }
    (item,) = expect(send("staff", "GET", _CASES), 200).json()["items"]
    assert (
        item["has_document"]
        is item["has_xray"]
        is item["has_confirmed_report"]
        is False
    )
    assert item["active_consultation_state"] is None


def test_case_creation_scope_and_pagination(scenario, consultation_schema):
    engine, users, send, _ = scenario
    doctor_case, doctor_path = _create(send, "owner")
    staff_case, staff_path = _create(send, "staff", users["owner"])
    _create(send, "doctor")
    with engine.connect() as connection:
        rows = {
            str(row.id): (row.created_by_user_id, row.responsible_doctor_id)
            for row in connection.execute(select(MedicalCase.__table__))
        }
        assert rows[doctor_case] == (users["owner"], users["owner"])
        assert rows[staff_case] == (users["staff"], users["owner"])
        assert connection.scalars(select(MedicalCaseMember.user_id)).all() == [
            users["staff"]
        ]
    for actor, path, can_manage in (
        ("owner", doctor_path, True),
        ("staff", staff_path, False),
    ):
        detail = expect(send(actor, "GET", path), 200).json()
        assert set(detail) == {
            "id",
            "created_at",
            "case_code",
            "document",
            "can_manage_access",
        }
        assert detail["document"] is None and detail["can_manage_access"] is can_manage
        result = expect(
            send(
                actor, "GET", _CASES, params={"case_code": detail["case_code"].lower()}
            ),
            200,
        ).json()
        assert [item["id"] for item in result["items"]] == [detail["id"]]
        assert result["items"][0]["case_code"] == detail["case_code"]
        assert (
            expect(
                send(
                    "doctor", "GET", _CASES, params={"case_code": detail["case_code"]}
                ),
                200,
            ).json()["items"]
            == []
        )
    document = MedicalDocument.__table__
    with engine.begin() as connection:
        connection.execute(
            document.insert().values(
                id=uuid4(),
                case_id=UUID(staff_case),
                original_filename="synthetic.pdf",
                size_bytes=10,
                page_count=1,
                content_sha256="a" * 64,
                uploaded_at=connection.scalar(
                    select(MedicalCase.created_at).where(
                        MedicalCase.id == UUID(staff_case)
                    )
                ),
            )
        )
    metadata = expect(send("staff", "GET", staff_path), 200).json()["document"]
    assert set(metadata) == {
        "id",
        "case_id",
        "original_filename",
        "size_bytes",
        "page_count",
        "uploaded_at",
    }
    assert metadata["case_id"] == staff_case
    expect(send("doctor", "GET", staff_path), 404, "NOT_FOUND")
    first = expect(send("owner", "GET", _CASES, params={"limit": 1}), 200).json()
    assert first["next_cursor"]
    second = expect(
        send(
            "owner", "GET", _CASES, params={"limit": 1, "cursor": first["next_cursor"]}
        ),
        200,
    ).json()
    assert second["next_cursor"] is None
    assert {first["items"][0]["id"], second["items"][0]["id"]} == {
        doctor_case,
        staff_case,
    }
    assert (
        expect(send("staff", "GET", _CASES), 200).json()["items"][0]["id"] == staff_case
    )
    expect(
        send("owner", "GET", _CASES, params={"cursor": "invalid"}),
        422,
        "VALIDATION_ERROR",
    )
    expect(
        send("staff", "POST", _CASES, json={"responsible_doctor_id": None}),
        422,
        "VALIDATION_ERROR",
    )
    expect(
        send(
            "staff", "POST", _CASES, json={"responsible_doctor_id": str(users["staff"])}
        ),
        409,
        "CASE_TARGET_INELIGIBLE",
    )
    expect(
        send(
            "owner",
            "POST",
            _CASES,
            json={"responsible_doctor_id": None, "extra": "ignored?"},
        ),
        422,
        "VALIDATION_ERROR",
    )
    expect(send("admin", "GET", _CASES), 403, "ACCESS_DENIED")
    expect(
        send("admin", "POST", _CASES, json={"responsible_doctor_id": None}),
        403,
        "ACCESS_DENIED",
    )
    absent = expect(
        send("doctor", "GET", f"{_CASES}/{uuid4()}"), 404, "NOT_FOUND"
    ).json()
    for role in ("doctor", "staff", "admin"):
        assert expect(send(role, "GET", doctor_path), 404, "NOT_FOUND").json() == absent
    expect(send(None, "GET", doctor_path), 401, "AUTHENTICATION_REQUIRED")
    expect(
        send(
            "owner",
            "POST",
            _CASES,
            json={"responsible_doctor_id": None},
            headers={"X-CSRF-Protection": "0"},
        ),
        403,
        "CSRF_REJECTED",
    )


def test_lookup_and_revalidation_under_account_lifecycle(scenario):
    _, users, send, new_session = scenario
    _, path = _create(send, "staff", users["owner"])
    first = expect(
        send("staff", "GET", f"{_ROOT}/assignees", params={"limit": 1}), 200
    ).json()
    second = expect(
        send(
            "staff",
            "GET",
            f"{_ROOT}/assignees",
            params={"limit": 1, "cursor": first["next_cursor"]},
        ),
        200,
    ).json()
    assert {UUID(row["id"]) for row in first["items"] + second["items"]} == {
        users["owner"],
        users["doctor"],
    }
    for row in first["items"] + second["items"]:
        assert set(row) == {"id", "role", "display_name"}
        assert row["role"] == "DOCTOR"
    assert second["next_cursor"] is None
    expect(send("owner", "GET", f"{_ROOT}/assignees"), 403, "ACCESS_DENIED")
    expect(send("staff", "GET", "/api/admin/users"), 403, "ACCESS_DENIED")
    lookup = f"{path}/member-candidates"
    assert expect(send("owner", "GET", lookup), 200).json()["items"] == [
        {
            "id": str(users["doctor"]),
            "display_name": "Synthetic user",
            "role": "DOCTOR",
        },
    ]
    expect(send("staff", "GET", lookup), 404, "NOT_FOUND")
    expect(send("doctor", "GET", lookup), 404, "NOT_FOUND")
    expect(send("admin", "GET", lookup), 404, "NOT_FOUND")

    doctor_admin = f"/api/admin/users/{users['doctor']}"
    doctor_member = f"{path}/members/{users['doctor']}"
    expect(send("admin", "POST", f"{doctor_admin}/lock"), 200)
    expect(send("owner", "PUT", doctor_member), 409, "CASE_TARGET_INELIGIBLE")
    expect(
        send(
            "staff",
            "POST",
            _CASES,
            json={"responsible_doctor_id": str(users["doctor"])},
        ),
        409,
        "CASE_TARGET_INELIGIBLE",
    )
    assert expect(send("owner", "GET", lookup), 200).json()["items"] == []
    expect(send("admin", "POST", f"{doctor_admin}/unlock"), 200)
    expect(send("doctor", "GET", path), 401, "AUTHENTICATION_REQUIRED")
    expect(send("owner", "PUT", doctor_member), 204)
    new_session("doctor")
    expect(send("doctor", "GET", path), 200)
    expect(send("admin", "PATCH", doctor_admin, json={"role": "ADMIN"}), 200)
    expect(send("doctor", "GET", path), 401, "AUTHENTICATION_REQUIRED")
    new_session("doctor")
    expect(send("doctor", "GET", path), 404, "NOT_FOUND")
    expect(send("admin", "PATCH", doctor_admin, json={"role": "DOCTOR"}), 200)
    new_session("doctor")
    expect(send("doctor", "GET", path), 200)


def test_membership_concurrent_idempotence_revoke_and_audit(scenario):
    engine, users, send, new_session = scenario
    _, path = _create(send, "staff", users["owner"])
    member = f"{path}/members/{users['doctor']}"
    for response in simultaneous(
        lambda: send("owner", "PUT", member),
        lambda: send("owner", "PUT", member),
    ):
        expect(response, 204)
    listed = expect(send("owner", "GET", f"{path}/members"), 200).json()["items"]
    assert {UUID(item["user_id"]) for item in listed} == {
        users["staff"],
        users["doctor"],
    }
    expect(send("doctor", "GET", f"{path}/members"), 404, "NOT_FOUND")
    expect(send("doctor", "PUT", f"{path}/members/{users['staff']}"), 404, "NOT_FOUND")
    expect(
        send("owner", "PUT", f"{path}/members/{users['admin']}"),
        409,
        "CASE_TARGET_INELIGIBLE",
    )
    expect(
        send("owner", "PUT", f"{path}/members/{users['owner']}"),
        409,
        "CASE_TARGET_INELIGIBLE",
    )
    expect(
        send("owner", "DELETE", f"{path}/members/{users['owner']}"),
        409,
        "CASE_TARGET_INELIGIBLE",
    )
    expect(send("owner", "DELETE", f"{path}/members/{uuid4()}"), 204)
    staff_member = f"{path}/members/{users['staff']}"
    for response in simultaneous(
        lambda: send("owner", "DELETE", staff_member),
        lambda: send("owner", "DELETE", staff_member),
    ):
        expect(response, 204)
    expect(send("staff", "GET", path), 404, "NOT_FOUND")
    staff_admin = f"/api/admin/users/{users['staff']}"
    expect(send("admin", "POST", f"{staff_admin}/lock"), 200)
    expect(send("admin", "POST", f"{staff_admin}/unlock"), 200)
    new_session("staff")
    expect(send("staff", "GET", path), 404, "NOT_FOUND")
    with engine.connect() as connection:
        audit = set(
            connection.execute(
                select(
                    AuditLog.action, AuditLog.actor_user_id, AuditLog.target_user_id
                ).where(AuditLog.action.like("CASE_%"))
            ).all()
        )
        assert audit == {
            ("CASE_CREATED", users["staff"], None),
            ("CASE_ACCESS_GRANTED", users["owner"], users["doctor"]),
            ("CASE_ACCESS_REVOKED", users["owner"], users["staff"]),
        }
        assert (
            len(
                connection.scalars(
                    select(AuditLog.id).where(AuditLog.action.like("CASE_%"))
                ).all()
            )
            == 3
        )
    events = expect(send("admin", "GET", "/api/admin/audit-logs"), 200).json()["items"]
    assert {
        event["action"] for event in events if event["action"].startswith("CASE_")
    } == {event[0] for event in audit}


def test_audit_failure_rolls_back_case_and_membership(scenario, monkeypatch):
    engine, users, send, _ = scenario
    _, path = _create(send, "owner")

    def fail(*args, **kwargs):
        raise AuditWriteError()

    monkeypatch.setattr(service, "write_audit", fail)
    expect(
        send(
            "staff", "POST", _CASES, json={"responsible_doctor_id": str(users["owner"])}
        ),
        503,
        "SERVICE_UNAVAILABLE",
    )
    expect(
        send("owner", "PUT", f"{path}/members/{users['staff']}"),
        503,
        "SERVICE_UNAVAILABLE",
    )
    with engine.connect() as connection:
        assert len(connection.scalars(select(MedicalCase.id)).all()) == 1
        assert connection.scalars(select(MedicalCaseMember.user_id)).all() == []
    expect(send("staff", "GET", path), 404, "NOT_FOUND")
