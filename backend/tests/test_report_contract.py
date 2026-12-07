import json
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from starlette.exceptions import HTTPException

from app.core.auth_http import auth_error
from app.db.auth_models import AuthenticationSession, User
from app.db.medical_record_models import MedicalCaseMember
from app.modules.authentication.access_tokens import issue_access_token
from app.modules.authorization.dependencies import Authorization, RequestAuthorization
from app.modules.reports import schemas
from app.modules.reports.authorization import (
    authorized_report_mutation,
    require_report_case,
)
from tests.auth_fixtures import (
    auth_clock,
    auth_config,
    auth_db_engine,
    auth_env,
    auth_schema,
)
from tests.test_medical_record_schema import insert_case, insert_user, medical_schema

__all__ = [
    "auth_clock",
    "auth_config",
    "auth_db_engine",
    "auth_env",
    "auth_schema",
    "medical_schema",
]

CONTRACT_PATH = (
    Path(__file__).resolve().parents[2]
    / "specs/005-report-generation/contracts/report-generation.openapi.json"
)


def test_schema_fields_align_with_openapi():
    document = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    expected = document["components"]["schemas"]
    for name, contract in expected.items():
        if name == "SourceState":
            assert set(
                schemas.SourceReadiness.model_json_schema()["properties"]["xray"][
                    "enum"
                ]
            ) == set(contract["enum"])
            continue
        schema = getattr(schemas, name).model_json_schema()
        assert set(schema["properties"]) == set(contract["properties"]), name
        assert set(schema["required"]) == set(contract["required"]), name
        assert schema["additionalProperties"] is False
    assert schemas.ExportProjection is schemas.ReportDocument
    assert set(document["components"]["responses"]) >= {
        "Unauthorized",
        "Forbidden",
        "ForbiddenWrite",
        "NotFound",
        "GenerationConflict",
        "ExportConflict",
        "Validation",
    }


@pytest.mark.parametrize(
    "code,status",
    [
        ("AUTHENTICATION_REQUIRED", 401),
        ("ACCESS_DENIED", 403),
        ("CSRF_REJECTED", 403),
        ("NOT_FOUND", 404),
        ("REPORT_SOURCE_CHANGED", 409),
        ("REPORT_CURRENT_CHANGED", 409),
        ("REPORT_NO_VALID_SOURCE", 409),
        ("REPORT_EXPORT_CHANGED", 409),
        ("VALIDATION_ERROR", 422),
        ("REPORT_UNAVAILABLE", 503),
        ("REPORT_EXPORT_FAILED", 503),
    ],
)
def test_report_errors_use_existing_envelope(code, status):
    response = auth_error(code)
    assert response.status_code == status
    assert response.headers["Cache-Control"] == "no-store"
    payload = schemas.Error.model_validate_json(response.body)
    assert payload.code == code
    assert payload.message
    if status == 401:
        assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "payload",
    [
        {"sourceToken": "G" * 64, "expectedCurrentReportId": None},
        {"sourceToken": "a" * 64},
        {"sourceToken": "a" * 64, "expectedCurrentReportId": "not a UUID"},
        {"sourceToken": "a" * 64, "expectedCurrentReportId": None, "extra": 1},
    ],
)
def test_invalid_generate_request(payload):
    with pytest.raises(ValidationError):
        schemas.GenerateRequest.model_validate(payload)


def test_snapshot_and_content_reject_inconsistent_evidence():
    case_id, doc_id = uuid4(), uuid4()
    source = schemas.SourceProvenance(
        kind="medical_record",
        state="valid",
        resourceId=doc_id,
        attemptId=None,
        resultUpdatedAt=None,
        providerId="mock",
        providerVersion=None,
    )
    citation = schemas.Citation(
        documentId=doc_id,
        page=1,
        sourceText="Triệu chứng: ho",
        rect=schemas.NormalizedBox(left=0, top=0, right=0.5, bottom=0.5),
    )
    medical = schemas.MedicalSourceSnapshot(
        provenance=source,
        documentDigest="a" * 64,
        facts=[schemas.MedicalFact(group="symptoms", value="Ho", citation=citation)],
    )
    xray = schemas.XraySourceSnapshot(
        provenance=schemas.SourceProvenance(
            kind="xray",
            state="missing",
            resourceId=None,
            attemptId=None,
            resultUpdatedAt=None,
            providerId=None,
            providerVersion=None,
        ),
        imageDigest=None,
        startedAt=None,
        predictions=[],
    )
    snapshot = schemas.SourceSnapshot(
        caseId=case_id, schemaVersion=1, medicalRecord=medical, xray=xray
    )
    assert (
        schemas.SourceSnapshot.model_validate_json(snapshot.model_dump_json())
        == snapshot
    )
    evidence = schemas.EvidenceReference(
        id="e1", kind="citation", citation=citation, xray=None
    )
    statement = schemas.ReportStatement(
        id="s1", group="symptoms", text="Ho", evidenceIds=["e1"]
    )
    assert schemas.ReportContent(
        warning="Mock AI",
        statements=[statement],
        gaps=[],
        checklist=[],
        evidence=[evidence],
    )
    with pytest.raises(ValidationError, match="same report"):
        schemas.ReportContent(
            warning="Mock AI",
            statements=[statement],
            gaps=[],
            checklist=[],
            evidence=[],
        )
    with pytest.raises(ValidationError, match="captured document"):
        schemas.MedicalSourceSnapshot(
            provenance=source,
            documentDigest="a" * 64,
            facts=[
                schemas.MedicalFact(
                    group="symptoms",
                    value="Ho",
                    citation=citation.model_copy(update={"documentId": uuid4()}),
                )
            ],
        )
    with pytest.raises(ValidationError, match="match its kind"):
        schemas.EvidenceReference(id="e1", kind="xray", citation=citation, xray=None)


def _request(engine, config, clock, user_id):
    now = clock()
    expires = now + timedelta(hours=1)
    session_id = uuid4()
    with engine.begin() as connection:
        connection.execute(
            AuthenticationSession.__table__.insert().values(
                id=session_id,
                user_id=user_id,
                created_at=now,
                last_activity_at=now,
                absolute_expires_at=expires,
            )
        )
    token = issue_access_token(
        config,
        user_id=user_id,
        session_id=session_id,
        now=now,
        absolute_expires_at=expires,
    ).access_token
    return RequestAuthorization(
        Authorization(engine, config, clock=clock), token, False
    )


def _assert_denied(error, status, code):
    assert (error.value.status_code, error.value.detail) == (status, code)


@pytest.mark.parametrize(
    "role,member,read_status,write_status",
    [
        ("OWNER", False, 200, 200),
        ("DOCTOR", True, 200, 200),
        ("DOCTOR", False, 404, 404),
        ("STAFF", True, 200, 403),
        ("STAFF", False, 404, 404),
        ("ADMIN", False, 404, 404),
    ],
)
def test_report_case_permission_matrix(
    medical_schema, auth_config, auth_clock, role, member, read_status, write_status
):
    with medical_schema.begin() as connection:
        owner = insert_user(connection)
        case_id = insert_case(connection, owner=owner)
        user_id = owner if role == "OWNER" else insert_user(connection, role=role)
        if member:
            connection.execute(
                MedicalCaseMember.__table__.insert().values(
                    case_id=case_id,
                    user_id=user_id,
                    granted_by_user_id=owner,
                    granted_at=auth_clock(),
                )
            )
    request = _request(medical_schema, auth_config, auth_clock, user_id)
    for export, status in ((False, read_status), (True, write_status)):
        with medical_schema.connect() as connection:
            if status == 200:
                assert (
                    require_report_case(request, connection, case_id, export=export)[
                        "id"
                    ]
                    == case_id
                )
            else:
                with pytest.raises(HTTPException) as error:
                    require_report_case(request, connection, case_id, export=export)
                _assert_denied(
                    error, status, "NOT_FOUND" if status == 404 else "ACCESS_DENIED"
                )
    if write_status == 200:
        with authorized_report_mutation(request, case_id) as (mutation, case):
            assert mutation.actor.user_id == user_id and case["id"] == case_id
    else:
        with (
            pytest.raises(HTTPException) as error,
            authorized_report_mutation(request, case_id),
        ):
            pytest.fail("Actor entered the mutation despite lacking permission.")
        _assert_denied(
            error, write_status, "NOT_FOUND" if write_status == 404 else "ACCESS_DENIED"
        )


def test_report_permission_rechecks_revocation_and_expired_session(
    medical_schema, auth_config, auth_clock
):
    with medical_schema.begin() as connection:
        owner = insert_user(connection)
        member = insert_user(connection)
        case_id = insert_case(connection, owner=owner)
        table = MedicalCaseMember.__table__
        connection.execute(
            table.insert().values(
                case_id=case_id,
                user_id=member,
                granted_by_user_id=owner,
                granted_at=auth_clock(),
            )
        )
    request = _request(medical_schema, auth_config, auth_clock, member)
    with authorized_report_mutation(request, case_id):
        pass
    with medical_schema.begin() as connection:
        connection.execute(table.delete().where(table.c.case_id == case_id))
    with (
        pytest.raises(HTTPException) as error,
        authorized_report_mutation(request, case_id),
    ):
        pytest.fail("Revoked member entered the mutation.")
    _assert_denied(error, 404, "NOT_FOUND")
    owner_request = _request(medical_schema, auth_config, auth_clock, owner)
    invalid = RequestAuthorization(owner_request.service, "invalid", False)
    with medical_schema.connect() as connection, pytest.raises(HTTPException) as error:
        require_report_case(invalid, connection, case_id)
    _assert_denied(error, 401, "AUTHENTICATION_REQUIRED")
    with medical_schema.begin() as connection:
        connection.execute(
            User.__table__.update()
            .where(User.__table__.c.id == owner)
            .values(status="LOCKED")
        )
    with (
        pytest.raises(HTTPException) as error,
        authorized_report_mutation(owner_request, case_id),
    ):
        pytest.fail("Locked owner entered the mutation.")
    _assert_denied(error, 401, "AUTHENTICATION_REQUIRED")
    with medical_schema.begin() as connection:
        connection.execute(
            User.__table__.update()
            .where(User.__table__.c.id == owner)
            .values(status="ACTIVE")
        )
    with authorized_report_mutation(owner_request, case_id):
        pass
    auth_clock.advance(timedelta(hours=2))
    with (
        pytest.raises(HTTPException) as error,
        authorized_report_mutation(owner_request, case_id),
    ):
        pytest.fail("Expired session entered the mutation.")
    _assert_denied(error, 401, "AUTHENTICATION_REQUIRED")
