"""HTTP routes for draft and confirmed doctor reports."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request, Response

from app.modules.authentication.router import RequestAuth, _errors
from app.modules.consultations import report_service
from app.modules.consultations.schemas import (
    ConfirmedDetail,
    ConfirmedHistory,
    ConfirmWrite,
    DoctorWorkspace,
    Draft,
    DraftWrite,
)
from app.modules.reports.schemas import ExportFormat

router = APIRouter(prefix="/api/medical-record/cases/{caseId}/doctor-reports")
_READ_ERRORS = _errors(401, 403, 404, 422, 503)
_WRITE_ERRORS = _errors(401, 403, 404, 409, 422, 503)


@router.get("", operation_id="getDoctorReportWorkspace", responses=_READ_ERRORS)
def get_workspace(
    caseId: UUID,
    auth: RequestAuth,
    aiReportId: Annotated[UUID | None, Query()] = None,
) -> DoctorWorkspace:
    return report_service.workspace(auth, caseId, selected_ai_report_id=aiReportId)


@router.put(
    "/ai/{aiReportId}/draft",
    operation_id="saveDoctorReportDraft",
    responses=_WRITE_ERRORS,
)
def save_draft(
    caseId: UUID,
    aiReportId: UUID,
    payload: DraftWrite,
    request: Request,
    auth: RequestAuth,
    idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> Draft:
    return report_service.save_draft(
        auth, caseId, aiReportId, payload, request, str(idempotency_key)
    )


@router.post(
    "/ai/{aiReportId}/draft/confirm",
    operation_id="confirmDoctorReport",
    status_code=201,
    responses={201: {"model": ConfirmedDetail}, **_WRITE_ERRORS},
)
def confirm_report(
    caseId: UUID,
    aiReportId: UUID,
    payload: ConfirmWrite,
    request: Request,
    auth: RequestAuth,
    idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> ConfirmedDetail:
    return report_service.confirm(
        auth, caseId, aiReportId, payload, request, str(idempotency_key)
    )


@router.get(
    "/confirmed", operation_id="listConfirmedDoctorReports", responses=_READ_ERRORS
)
def list_confirmed(
    caseId: UUID,
    auth: RequestAuth,
    beforeVersion: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ConfirmedHistory:
    return report_service.history(
        auth, caseId, before_version=beforeVersion, limit=limit
    )


@router.get(
    "/confirmed/{confirmedReportId}",
    operation_id="getConfirmedDoctorReport",
    responses=_READ_ERRORS,
)
def get_confirmed(
    caseId: UUID, confirmedReportId: UUID, auth: RequestAuth
) -> ConfirmedDetail:
    return report_service.get_confirmed(auth, caseId, confirmedReportId)


@router.get(
    "/confirmed/{confirmedReportId}/export/{format}",
    operation_id="exportConfirmedDoctorReport",
    response_class=Response,
    responses={
        200: {
            "headers": {
                "Cache-Control": {"required": True, "schema": {"type": "string"}},
                "Content-Disposition": {
                    "required": True,
                    "schema": {"type": "string"},
                },
            },
            "content": {
                "application/pdf": {"schema": {"type": "string", "format": "binary"}},
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/ConfirmedDetail"}
                },
            },
        },
        **_errors(401, 403, 404, 409, 422, 503),
    },
)
def export_confirmed(
    caseId: UUID,
    confirmedReportId: UUID,
    format: ExportFormat,
    auth: RequestAuth,
) -> Response:
    data = report_service.export_confirmed(auth, caseId, confirmedReportId, format)
    return Response(
        content=data,
        media_type="application/pdf" if format == "pdf" else "application/json",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f'attachment; filename="doctor-report-{confirmedReportId}.{format}"',
        },
    )


__all__ = ["router"]
