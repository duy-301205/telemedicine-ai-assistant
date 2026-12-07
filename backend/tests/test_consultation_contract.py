import json
from datetime import UTC, datetime, timedelta
from inspect import signature
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI
from pydantic import SecretStr, ValidationError
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema, DropSchema
from starlette.exceptions import HTTPException
from starlette.requests import Request

from app.db.auth_models import AuthenticationSession
from app.db.medical_record_models import MedicalCaseMember
from app.modules.authentication.access_tokens import issue_access_token
from app.modules.authorization.dependencies import Authorization, RequestAuthorization
from app.modules.consultations import schemas
from app.modules.consultations.authorization import (
    authorized_consultation_mutation,
    require_consultation_read,
    require_doctor_case,
    require_origin_csrf,
    require_responsible_doctor,
)
from app.modules.consultations.idempotency import (
    canonical_request_digest,
    mutation_receipt_key,
)
from app.modules.consultations.schemas import (
    ConsultationDoctor,
    ConsultationStaff,
    ConsultationSummary,
    DoctorContent,
    DoctorEdit,
    ZoomHostJoin,
    ZoomLinkJoin,
    ZoomParticipantJoin,
)
from app.modules.consultations.zoom_adapter import (
    OAuthTokenGrant,
    ZoomAdapterProtocol,
    ZoomZak,
)
from tests.auth_fixtures import auth_clock, auth_config, auth_env, auth_schema
from tests.test_medical_record_schema import insert_case, insert_user, medical_schema

__all__ = [
    "auth_clock",
    "auth_config",
    "auth_env",
    "auth_schema",
    "medical_schema",
]


@pytest.fixture
def auth_db_engine(test_database_url):
    """Use a longer bounded DDL timeout for this emulated PostgreSQL fixture."""
    url = make_url(test_database_url)
    schema = f"consultation_contract_{uuid4().hex}"
    admin_engine = create_engine(
        url,
        poolclass=NullPool,
        connect_args={
            "connect_timeout": 2,
            "options": "-c statement_timeout=30000",
        },
        hide_parameters=True,
    )
    engine = create_engine(
        url,
        poolclass=NullPool,
        connect_args={
            "connect_timeout": 2,
            "options": f"-c search_path={schema} -c statement_timeout=30000",
        },
        hide_parameters=True,
    )
    try:
        with admin_engine.begin() as connection:
            connection.execute(CreateSchema(schema))
        try:
            yield engine
        finally:
            engine.dispose()
            with admin_engine.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
    finally:
        admin_engine.dispose()


@pytest.fixture
def auth_setup(medical_schema, auth_config, auth_clock):
    authorizer = Authorization(medical_schema, auth_config, clock=auth_clock)
    now = auth_clock()

    def session_for(user_id):
        session_id = uuid4()
        with medical_schema.begin() as connection:
            connection.execute(
                AuthenticationSession.__table__.insert().values(
                    id=session_id,
                    user_id=user_id,
                    created_at=now,
                    last_activity_at=now,
                    absolute_expires_at=now + timedelta(hours=1),
                )
            )
        token = issue_access_token(
            auth_config,
            user_id=user_id,
            session_id=session_id,
            now=now,
            absolute_expires_at=now + timedelta(hours=1),
        ).access_token
        return RequestAuthorization(authorizer, token, False)

    return medical_schema, now, session_for


def _request(method, origin, csrf="1"):
    app = FastAPI()
    app.state.auth_config = type("Config", (), {"origin": "http://127.0.0.1:5173"})()
    headers = []
    if origin is not None:
        headers.append((b"origin", origin.encode("ascii")))
    if csrf is not None:
        headers.append((b"x-csrf-protection", csrf.encode("ascii")))
    return Request({"type": "http", "method": method, "headers": headers, "app": app})


def test_component_schema_inventory_matches_openapi_contract():
    expected = {
        "Error",
        "DoctorEdit",
        "DoctorContent",
        "EffectiveStatement",
        "SourceState",
        "Draft",
        "DraftWrite",
        "ConfirmWrite",
        "ConfirmedSummary",
        "ConfirmedDetail",
        "DoctorWorkspace",
        "ConfirmedHistory",
        "ConsultationSummary",
        "MeetingReadiness",
        "Outcome",
        "ConsultationDoctor",
        "ConsultationStaff",
        "ConsultationRead",
        "ConsultationHistory",
        "ConsultationCreate",
        "PreparationWrite",
        "RevisionWrite",
        "OutcomeWrite",
        "CompleteWrite",
        "JoinRequest",
        "ZoomJoinConfig",
        "ZoomHostJoin",
        "ZoomParticipantJoin",
        "ZoomLinkJoin",
        "ZoomHostAuthorizationStart",
    }
    assert set(schemas.__all__) == expected
    for name in expected - {"ConsultationRead", "ZoomJoinConfig"}:
        model = getattr(schemas, name)
        assert model.model_config["extra"] == "forbid"
        assert model.model_config["hide_input_in_errors"] is True
    contract_path = (
        Path(__file__).resolve().parents[2]
        / "specs"
        / "006-telemedicine-consultation"
        / "contracts"
        / "telemedicine-consultation.openapi.json"
    )
    contract = json.loads(contract_path.read_text(encoding="utf-8"))["components"][
        "schemas"
    ]
    assert set(contract) == expected
    for name in expected - {"ConsultationRead", "ZoomJoinConfig"}:
        generated = getattr(schemas, name).model_json_schema(by_alias=True)
        assert set(generated["properties"]) == set(contract[name]["properties"])
        assert set(generated.get("required", ())) == set(contract[name]["required"])


def test_doctor_content_and_consultation_dtos_reject_contract_violations():
    content = DoctorContent(
        edits=[DoctorEdit(statementId="ai-1", replacement="Updated finding")],
        notes=None,
    )
    assert content.model_dump(by_alias=True)["edits"][0]["statementId"] == "ai-1"
    with pytest.raises(ValidationError):
        DoctorContent.model_validate({"edits": [], "notes": None, "source": "forged"})
    with pytest.raises(ValidationError):
        DoctorEdit(statementId="ai-1", replacement=" untrimmed")
    with pytest.raises(ValidationError):
        DoctorEdit(statementId="ai-1", replacement="x\x00y")

    summary = ConsultationSummary(
        id=uuid4(),
        sequence=1,
        state="IN_PROGRESS",
        createdAt=datetime.now(UTC),
        startedAt=datetime.now(UTC),
        completedAt=None,
    )
    staff = ConsultationStaff(summary=summary)
    assert set(staff.model_dump(by_alias=True)) == {"summary"}
    with pytest.raises(ValidationError):
        ConsultationStaff.model_validate({"summary": summary, "meeting": {}})
    with pytest.raises(ValidationError):
        ConsultationDoctor.model_validate({"summary": summary})


def test_zoom_join_union_keeps_host_zak_separate_and_redacts_repr():
    expires = datetime.now(UTC)
    host = ZoomHostJoin(
        mode="EMBEDDED",
        meetingNumber="123456789",
        signature="sdk-signature-secret",
        passcode="passcode-secret",
        displayName="Synthetic Host",
        expiresAt=expires,
        actorRole="HOST",
        zak="host-zak-secret",
    )
    assert "host-zak-secret" not in repr(host)
    assert "sdk-signature-secret" not in repr(host)
    participant = ZoomParticipantJoin(
        mode="EMBEDDED",
        meetingNumber="123456789",
        signature="sdk-signature",
        passcode="room-passcode",
        displayName="Synthetic Participant",
        expiresAt=expires,
        actorRole="PARTICIPANT",
    )
    assert "zak" not in participant.model_dump()
    with pytest.raises(ValidationError):
        ZoomParticipantJoin.model_validate(
            participant.model_dump() | {"zak": "forged-host-zak"}
        )
    with pytest.raises(ValidationError):
        ZoomLinkJoin(mode="LINK", url="https://zoom.us.attacker.invalid/j/123456789")
    with pytest.raises(ValidationError):
        ZoomLinkJoin(mode="LINK", url="https://zoom.us/j/123456789?pwd=secret")


def test_zoom_adapter_boundary_cannot_pass_zak_to_participant_signing():
    assert {
        "authorization_url",
        "exchange_authorization_code",
        "get_identity",
        "get_zak",
    } <= set(ZoomAdapterProtocol.__dict__)
    assert "zak" in signature(ZoomAdapterProtocol.sign_host_meeting_sdk).parameters
    assert (
        "zak"
        not in signature(ZoomAdapterProtocol.sign_participant_meeting_sdk).parameters
    )
    now = datetime.now(UTC)
    grant = OAuthTokenGrant(
        access_token=SecretStr("oauth-access-secret"),
        expires_at=now,
        scopes=("user:read:user",),
        refresh_token=SecretStr("oauth-refresh-secret"),
    )
    zak = ZoomZak(value=SecretStr("host-zak-secret"), expires_at=now)
    assert "oauth-access-secret" not in repr(grant)
    assert "oauth-refresh-secret" not in repr(grant)
    assert "host-zak-secret" not in repr(zak)


def test_canonical_digest_and_receipt_scope_are_stable():
    first = {"expectedRevision": 2, "notes": "Nội dung", "result": None}
    equivalent = {"result": None, "notes": "Nội dung", "expectedRevision": 2}
    assert canonical_request_digest(first) == canonical_request_digest(equivalent)
    assert canonical_request_digest(first) != canonical_request_digest(
        first | {"expectedRevision": 3}
    )
    omitted_meeting_key = schemas.PreparationWrite(
        expectedRevision=1, confirmedReportId=uuid4()
    )
    assert "meetingKey" not in omitted_meeting_key.model_dump(
        by_alias=True, exclude_unset=True
    )
    scope = mutation_receipt_key(
        actor_user_id=uuid4(),
        case_id=uuid4(),
        operation="SAVE_OUTCOME",
        target_key=str(uuid4()),
        idempotency_key="retry-key-1",
    )
    assert scope.operation == "SAVE_OUTCOME"
    with pytest.raises(HTTPException) as denied:
        mutation_receipt_key(
            actor_user_id=scope.actor_user_id,
            case_id=scope.case_id,
            operation="BEGIN_OAUTH",
            target_key="room",
            idempotency_key="retry-key-1",
        )
    assert denied.value.status_code == 422


def test_origin_csrf_guard_requires_exact_single_origin_and_token(auth_config):
    require_origin_csrf(_request("POST", auth_config.origin), auth_config)
    for request in (
        _request("POST", "null"),
        _request("POST", None),
        _request("POST", auth_config.origin, None),
        _request("GET", auth_config.origin),
    ):
        with pytest.raises(HTTPException):
            require_origin_csrf(request, auth_config)
    duplicate = _request("POST", auth_config.origin)
    duplicate.scope["headers"].append((b"origin", auth_config.origin.encode("ascii")))
    with pytest.raises(HTTPException) as denied:
        require_origin_csrf(duplicate, auth_config)
    assert denied.value.detail == "CSRF_REJECTED"


def test_role_matrix_case_scope_before_operation_permission(auth_setup, auth_config):
    engine, now, session_for = auth_setup
    with engine.begin() as connection:
        responsible = insert_user(connection)
        doctor_member = insert_user(connection)
        staff_member = insert_user(connection, role="STAFF")
        admin = insert_user(connection, role="ADMIN")
        outsider = insert_user(connection)
        case_id = insert_case(connection, owner=responsible)
        for user_id in (doctor_member, staff_member, admin):
            connection.execute(
                MedicalCaseMember.__table__.insert().values(
                    case_id=case_id,
                    user_id=user_id,
                    granted_by_user_id=responsible,
                    granted_at=now,
                )
            )

    credentials = {
        user: session_for(user)
        for user in (responsible, doctor_member, staff_member, admin, outsider)
    }
    with engine.connect() as connection:
        assert require_consultation_read(
            credentials[responsible], connection, case_id
        ).responsible_doctor
        assert require_consultation_read(
            credentials[doctor_member], connection, case_id
        ).full_clinical_access
        assert not require_consultation_read(
            credentials[staff_member], connection, case_id
        ).full_clinical_access
        for user in (admin, outsider):
            with pytest.raises(HTTPException) as hidden:
                require_doctor_case(credentials[user], connection, case_id)
            assert hidden.value.status_code == 404
        with pytest.raises(HTTPException) as staff_denied:
            require_doctor_case(credentials[staff_member], connection, case_id)
        assert staff_denied.value.status_code == 403
        with pytest.raises(HTTPException) as host_only:
            require_responsible_doctor(credentials[doctor_member], connection, case_id)
        assert host_only.value.status_code == 403

    request = _request("POST", auth_config.origin)
    with authorized_consultation_mutation(
        credentials[doctor_member], request, case_id
    ) as (_, access):
        assert access.full_clinical_access and not access.responsible_doctor
    with pytest.raises(HTTPException) as staff_mutation:
        with authorized_consultation_mutation(
            credentials[staff_member], request, case_id
        ):
            pytest.fail("STAFF must not mutate clinical resources")
    assert staff_mutation.value.status_code == 403
    with pytest.raises(HTTPException) as host_privilege:
        with authorized_consultation_mutation(
            credentials[doctor_member], request, case_id, host_only=True
        ):
            pytest.fail("Doctor member must not receive host-only privileges")
    assert host_privilege.value.status_code == 403

    bad_origin = _request("POST", "null")
    with pytest.raises(HTTPException) as csrf_denied:
        with authorized_consultation_mutation(
            credentials[responsible], bad_origin, case_id, host_only=True
        ):
            pytest.fail("Bad Origin must be rejected before mutation")
    assert csrf_denied.value.detail == "CSRF_REJECTED"
