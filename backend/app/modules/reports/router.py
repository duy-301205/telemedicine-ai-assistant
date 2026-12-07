from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response

from app.modules.authentication.router import RequestAuth, _errors
from app.modules.reports import service
from app.modules.reports.schemas import (
    GenerateRequest,
    History,
    ReportDetail,
    Workspace,
)

router = APIRouter(prefix="/api/medical-record/cases/{caseId}/reports")
_READ_ERRORS = _errors(401, 403, 404, 422, 503)
_WRITE_ERRORS = _errors(401, 403, 404, 409, 422, 503)


@router.get("", operation_id="getReportWorkspace", responses=_READ_ERRORS)
def get_workspace(caseId: UUID, auth: RequestAuth) -> Workspace:
    return service.workspace(auth, caseId)


@router.post(
    "",
    operation_id="generateReport",
    responses={201: {"model": ReportDetail}, **_WRITE_ERRORS},
)
def generate_report(
    caseId: UUID,
    payload: GenerateRequest,
    response: Response,
    auth: RequestAuth,
) -> ReportDetail:
    version, created = service.generate(auth, caseId, payload)
    response.status_code = 201 if created else 200
    return version


@router.get("/history", operation_id="listReportHistory", responses=_READ_ERRORS)
def list_history(
    caseId: UUID,
    auth: RequestAuth,
    beforeVersion: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> History:
    return service.history(auth, caseId, before_version=beforeVersion, limit=limit)


@router.get("/{reportId}", operation_id="getReportVersion", responses=_READ_ERRORS)
def get_version(caseId: UUID, reportId: UUID, auth: RequestAuth) -> ReportDetail:
    return service.get_version(auth, caseId, reportId)
