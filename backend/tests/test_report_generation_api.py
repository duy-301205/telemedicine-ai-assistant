import json
from pathlib import Path

import pytest
from starlette.exceptions import HTTPException

from app.db.medical_record_models import MedicalCaseMember
from app.modules.reports.authorization import authorized_report_mutation
from app.modules.reports.schemas import GenerateRequest, Generator, SourceReadiness
from tests.test_medical_record_schema import insert_case, insert_user
from tests.test_report_contract import (
    _request,
    auth_clock,
    auth_config,
    auth_db_engine,
    auth_env,
    auth_schema,
)
from tests.test_xray_models import medical_schema, xray_schema

__all__ = [
    "auth_clock",
    "auth_config",
    "auth_db_engine",
    "auth_env",
    "auth_schema",
    "medical_schema",
    "xray_schema",
]


def test_prepares_workspace_and_generate_contract_checks():
    file = (
        Path(__file__).resolve().parents[2]
        / "specs/005-report-generation/contracts/report-generation.openapi.json"
    )
    contract = json.loads(file.read_text(encoding="utf-8"))
    route = contract["paths"]["/api/medical-record/cases/{caseId}/reports"]
    schemas = contract["components"]["schemas"]
    assert route["get"]["operationId"] == "getReportWorkspace"
    assert route["post"]["operationId"] == "generateReport"
    assert {"200", "201", "403", "404", "409"} <= route["post"]["responses"].keys()
    assert (
        route["post"]["requestBody"]["content"]["application/json"]["schema"]["$ref"]
        == "#/components/schemas/GenerateRequest"
    )
    for dto in (SourceReadiness, GenerateRequest):
        assert set(dto.model_fields) == set(schemas[dto.__name__]["required"])


def test_workspace_read_projection_reuses_case_scope(
    xray_schema, auth_config, auth_clock
):
    from app.modules.reports.sources import read_source_snapshot, source_readiness

    with xray_schema.begin() as connection:
        owner = insert_user(connection)
        staff = insert_user(connection, role="STAFF")
        admin = insert_user(connection, role="ADMIN")
        case_id = insert_case(connection, owner=owner)
        other = insert_case(connection, owner=owner)
        table = MedicalCaseMember.__table__
        connection.execute(
            table.insert().values(
                case_id=case_id,
                user_id=staff,
                granted_by_user_id=owner,
                granted_at=auth_clock(),
            )
        )
    staff_auth = _request(xray_schema, auth_config, auth_clock, staff)
    admin_auth = _request(xray_schema, auth_config, auth_clock, admin)
    doctor_auth = _request(xray_schema, auth_config, auth_clock, owner)
    with xray_schema.connect() as connection:
        source = read_source_snapshot(staff_auth, connection, case_id)
        assert not source_readiness(
            source, Generator(id="mock", version="1")
        ).canGenerate
        for auth, ident in ((staff_auth, other), (admin_auth, case_id)):
            with pytest.raises(HTTPException) as rejected:
                read_source_snapshot(auth, connection, ident)
            assert (rejected.value.status_code, rejected.value.detail) == (
                404,
                "NOT_FOUND",
            )
    with (
        pytest.raises(HTTPException) as rejected,
        authorized_report_mutation(staff_auth, case_id),
    ):
        pytest.fail("STAFF entered generation context")
    assert (rejected.value.status_code, rejected.value.detail) == (403, "ACCESS_DENIED")
    with authorized_report_mutation(doctor_auth, case_id) as (mutation, case):
        from app.modules.reports.sources import project_sources

        assert project_sources(mutation.connection, case["id"]).caseId == case_id
    with xray_schema.begin() as connection:
        connection.execute(table.delete().where(table.c.case_id == case_id))
    with xray_schema.connect() as connection, pytest.raises(HTTPException) as rejected:
        read_source_snapshot(staff_auth, connection, case_id)
    assert rejected.value.status_code == 404
