"""HTTP routes for draft and confirmed doctor reports."""

import os
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request, Response
from fastapi.responses import RedirectResponse
from starlette.exceptions import HTTPException

from app.modules.authentication.router import RequestAuth, _errors
from app.modules.consultations import report_service, service, zoom_service
from app.modules.consultations.schemas import (
    CompleteWrite,
    ConfirmedDetail,
    ConfirmedHistory,
    ConfirmWrite,
    ConsultationCreate,
    ConsultationDoctor,
    ConsultationHistory,
    ConsultationRead,
    DoctorWorkspace,
    Draft,
    DraftWrite,
    JoinRequest,
    OutcomeWrite,
    PreparationWrite,
    RevisionWrite,
    ZoomHostAuthorizationStart,
    ZoomJoinConfig,
)
from app.modules.consultations.zoom_oauth import CALLBACK_PATH, zoom_adapter_mode
from app.modules.reports.schemas import ExportFormat

router = APIRouter(prefix="/api/medical-record/cases/{caseId}/doctor-reports")
consultation_router = APIRouter(
    prefix="/api/medical-record/cases/{caseId}/consultations"
)
_READ_ERRORS = _errors(401, 403, 404, 422, 503)
_WRITE_ERRORS = _errors(401, 403, 404, 409, 422, 503)
zoom_callback_router = APIRouter()


@consultation_router.post(
    "/{consultationId}/join-config",
    operation_id="issueConsultationJoinConfig",
    responses=_WRITE_ERRORS,
)
def issue_join(
    caseId: UUID,
    consultationId: UUID,
    payload: JoinRequest,
    request: Request,
    auth: RequestAuth,
) -> ZoomJoinConfig:
    return zoom_service.issue_join(auth, request, caseId, consultationId, payload)


def _secure_zoom_cookie() -> bool:
    return not (
        zoom_adapter_mode() == "mock"
        and os.environ.get("AUTH_ALLOW_HTTP_LOOPBACK") == "1"
    )


@consultation_router.post(
    "/{consultationId}/zoom-authorization",
    operation_id="beginConsultationZoomAuthorization",
    responses={
        200: {"headers": {"Set-Cookie": {"schema": {"type": "string"}}}},
        **_WRITE_ERRORS,
    },
)
def begin_zoom(
    caseId: UUID,
    consultationId: UUID,
    request: Request,
    response: Response,
    auth: RequestAuth,
) -> ZoomHostAuthorizationStart:
    result, cookie = zoom_service.begin(auth, request, caseId, consultationId)
    response.set_cookie(
        zoom_service.COOKIE,
        cookie,
        path=CALLBACK_PATH,
        max_age=300,
        secure=_secure_zoom_cookie(),
        httponly=True,
        samesite="lax",
    )
    return result


@zoom_callback_router.get(
    CALLBACK_PATH,
    operation_id="completeConsultationZoomAuthorization",
    status_code=303,
    response_class=RedirectResponse,
    responses={
        303: {
            "headers": {
                "Cache-Control": {"schema": {"type": "string", "const": "no-store"}},
                "Location": {"schema": {"type": "string", "pattern": "^/[^/]"}},
                "Referrer-Policy": {
                    "schema": {"type": "string", "const": "no-referrer"}
                },
            }
        },
        **{
            status: {
                **response,
                "headers": {
                    "Cache-Control": {
                        "schema": {"type": "string", "const": "no-store"}
                    },
                    "Referrer-Policy": {
                        "schema": {"type": "string", "const": "no-referrer"}
                    },
                },
            }
            for status, response in _errors(400, 403, 503).items()
        },
    },
    openapi_extra={
        "security": [],
        "parameters": [
            {
                "name": name,
                "in": "query",
                "required": name == "state",
                "schema": {"type": "string", "minLength": 1, "maxLength": 4096},
            }
            for name in ("state", "code", "error")
        ],
    },
)
def zoom_callback(request: Request) -> RedirectResponse:
    params = {}
    for name in ("state", "code", "error"):
        values = request.query_params.getlist(name)
        if len(values) > 1 or (values and not 1 <= len(values[0]) <= 4096):
            raise HTTPException(400, "ZOOM_OAUTH_INVALID")
        params[name] = values[0] if values else None
    if not params["state"] or bool(params["code"]) == bool(params["error"]):
        raise HTTPException(400, "ZOOM_OAUTH_INVALID")
    case_id = zoom_service.complete_callback(
        params["state"],
        request.cookies.get(zoom_service.COOKIE),
        params["code"],
        params["error"],
    )
    response = RedirectResponse(
        f"/medical-record/cases/{case_id}?tab=consultation",
        status_code=303,
        headers={"Referrer-Policy": "no-referrer"},
    )
    response.delete_cookie(
        zoom_service.COOKIE,
        path=CALLBACK_PATH,
        secure=_secure_zoom_cookie(),
        httponly=True,
        samesite="lax",
    )
    return response


@consultation_router.post(
    "", operation_id="createConsultation", status_code=201, responses=_WRITE_ERRORS
)
def createConsultation(
    caseId: UUID,
    payload: ConsultationCreate,
    request: Request,
    auth: RequestAuth,
    key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> ConsultationDoctor:
    return service.mutate(
        auth, request, caseId, "CREATE_CONSULTATION", payload, str(key)
    )


@consultation_router.put(
    "/{consultationId}/preparation",
    operation_id="updateConsultationPreparation",
    status_code=200,
    responses=_WRITE_ERRORS,
)
def updateConsultationPreparation(
    caseId: UUID,
    consultationId: UUID,
    payload: PreparationWrite,
    request: Request,
    auth: RequestAuth,
    key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> ConsultationDoctor:
    return service.mutate(
        auth, request, caseId, "UPDATE_PREPARATION", payload, str(key), consultationId
    )


@consultation_router.post(
    "/{consultationId}/start",
    operation_id="startConsultation",
    status_code=200,
    responses=_WRITE_ERRORS,
)
def startConsultation(
    caseId: UUID,
    consultationId: UUID,
    payload: RevisionWrite,
    request: Request,
    auth: RequestAuth,
    key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> ConsultationDoctor:
    return service.mutate(
        auth, request, caseId, "START_CONSULTATION", payload, str(key), consultationId
    )


@consultation_router.put(
    "/{consultationId}/outcome",
    operation_id="saveConsultationOutcome",
    status_code=200,
    responses=_WRITE_ERRORS,
)
def saveConsultationOutcome(
    caseId: UUID,
    consultationId: UUID,
    payload: OutcomeWrite,
    request: Request,
    auth: RequestAuth,
    key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> ConsultationDoctor:
    return service.mutate(
        auth, request, caseId, "SAVE_OUTCOME", payload, str(key), consultationId
    )


@consultation_router.post(
    "/{consultationId}/complete",
    operation_id="completeConsultation",
    status_code=200,
    responses=_WRITE_ERRORS,
)
def completeConsultation(
    caseId: UUID,
    consultationId: UUID,
    payload: CompleteWrite,
    request: Request,
    auth: RequestAuth,
    key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> ConsultationDoctor:
    return service.mutate(
        auth,
        request,
        caseId,
        "COMPLETE_CONSULTATION",
        payload,
        str(key),
        consultationId,
    )


@consultation_router.get("", operation_id="listConsultations", responses=_READ_ERRORS)
def list_consultations(
    caseId: UUID,
    auth: RequestAuth,
    beforeSequence: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ConsultationHistory:
    return service.history(auth, caseId, before_sequence=beforeSequence, limit=limit)


@consultation_router.get(
    "/{consultationId}", operation_id="getConsultation", responses=_READ_ERRORS
)
def get_consultation(
    caseId: UUID, consultationId: UUID, auth: RequestAuth
) -> ConsultationRead:
    return service.get_consultation(auth, caseId, consultationId)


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
