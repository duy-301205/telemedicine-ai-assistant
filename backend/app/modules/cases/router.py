from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException

from app.modules.authentication.router import RequestAuth, _errors
from app.modules.cases import service

router = APIRouter(prefix="/api/medical-record")
Limit = Annotated[int, Query(ge=1, le=100)]
CaseCursor = Annotated[str, Query(max_length=512)]
CaseCodeQuery = Annotated[str, Query(pattern=r"^[Mm][Cc][0-9]{1,19}$")]
_CASE_ERRORS = _errors(401, 403, 404, 422, 500, 503)
_MEMBERSHIP_ERRORS = _errors(401, 403, 404, 409, 422, 500, 503)


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateCase(StrictBody):
    responsible_doctor_id: UUID | None


class CreatedCase(StrictBody):
    id: UUID
    created_at: datetime
    case_code: Annotated[str, Field(pattern=r"^MC[0-9]{3,19}$")]


ActiveState = Literal["PREPARING", "IN_PROGRESS"]
Count = Annotated[int, Field(ge=0)]


class CaseSummary(CreatedCase):
    has_document: bool
    has_xray: bool
    has_confirmed_report: bool
    active_consultation_state: ActiveState | None


class CaseCounts(StrictBody):
    total_cases: Count
    active_consultation_cases: Count


class DoctorCaseCounts(CaseCounts):
    responsible_cases: Count
    pending_confirmation_cases: Count
    completed_consultation_cases: Count


class StaffCaseCounts(CaseCounts):
    missing_document_cases: Count
    missing_xray_cases: Count


class CaseList(StrictBody):
    items: list[CaseSummary]
    next_cursor: Annotated[str, Field(max_length=512)] | None


class Document(StrictBody):
    id: UUID
    case_id: UUID
    original_filename: Annotated[str, Field(min_length=1, max_length=255)]
    size_bytes: Annotated[int, Field(ge=1, le=10485760)]
    page_count: Annotated[int, Field(ge=1, le=2)]
    uploaded_at: datetime


class CaseDetail(CreatedCase):
    document: Document | None
    can_manage_access: bool


class CaseMember(StrictBody):
    user_id: UUID
    granted_at: datetime


class CaseMembers(StrictBody):
    items: list[CaseMember]


class AccountOption(StrictBody):
    id: UUID
    display_name: str
    role: Literal["DOCTOR", "STAFF"]


class AssigneeOption(AccountOption):
    role: Literal["DOCTOR"]


class AccountOptionPage(StrictBody):
    items: list[AccountOption]
    next_cursor: UUID | None


class AssigneeOptionPage(AccountOptionPage):
    items: list[AssigneeOption]


async def _require_empty_body(request: Request) -> None:
    async for chunk in request.stream():
        if chunk:
            raise HTTPException(422, detail="VALIDATION_ERROR")


@router.get(
    "/cases",
    operation_id="listCases",
    response_model=CaseList,
    responses=_errors(401, 403, 422, 500, 503),
)
def list_cases(
    auth: RequestAuth,
    limit: Limit = 25,
    cursor: CaseCursor | None = None,
    case_code: CaseCodeQuery | None = None,
):
    return service.list_cases(auth, limit, cursor, case_code)


@router.post(
    "/cases",
    operation_id="createCase",
    status_code=201,
    response_model=CreatedCase,
    responses={
        **_errors(401, 403, 409, 422, 500, 503),
        201: {
            "headers": {
                "Location": {"schema": {"type": "string", "format": "uri-reference"}}
            }
        },
    },
)
def create_case(body: CreateCase, auth: RequestAuth, response: Response):
    case = service.create_case(auth, body.responsible_doctor_id)
    response.headers["Location"] = f"/api/medical-record/cases/{case['id']}"
    return case


@router.get(
    "/cases/summary",
    operation_id="getCaseSummary",
    response_model=DoctorCaseCounts | StaffCaseCounts,
    responses=_errors(401, 403, 422, 500, 503),
)
def get_case_summary(auth: RequestAuth):
    return service.get_case_summary(auth)


@router.get(
    "/cases/{caseId}",
    operation_id="getCase",
    response_model=CaseDetail,
    responses=_CASE_ERRORS,
)
def get_case(caseId: UUID, auth: RequestAuth):
    return service.get_case(auth, caseId)


@router.get(
    "/cases/{caseId}/members",
    operation_id="listCaseMembers",
    response_model=CaseMembers,
    responses=_CASE_ERRORS,
)
def list_members(caseId: UUID, auth: RequestAuth):
    return service.list_members(auth, caseId)


@router.put(
    "/cases/{caseId}/members/{userId}",
    operation_id="grantCaseAccess",
    status_code=204,
    responses=_MEMBERSHIP_ERRORS,
    dependencies=[Depends(_require_empty_body)],
)
def grant_membership(caseId: UUID, userId: UUID, auth: RequestAuth):
    service.change_membership(auth, caseId, userId, grant=True)
    return Response(status_code=204)


@router.delete(
    "/cases/{caseId}/members/{userId}",
    operation_id="revokeCaseAccess",
    status_code=204,
    responses=_MEMBERSHIP_ERRORS,
    dependencies=[Depends(_require_empty_body)],
)
def revoke_membership(caseId: UUID, userId: UUID, auth: RequestAuth):
    service.change_membership(auth, caseId, userId, grant=False)
    return Response(status_code=204)


@router.get(
    "/assignees",
    operation_id="listCaseAssignees",
    response_model=AssigneeOptionPage,
    responses=_errors(401, 403, 422, 500, 503),
)
def list_assignees(auth: RequestAuth, limit: Limit = 25, cursor: UUID | None = None):
    return service.list_account_options(auth, case_id=None, limit=limit, cursor=cursor)


@router.get(
    "/cases/{caseId}/member-candidates",
    operation_id="listCaseMemberCandidates",
    response_model=AccountOptionPage,
    responses=_CASE_ERRORS,
)
def list_member_candidates(
    caseId: UUID, auth: RequestAuth, limit: Limit = 25, cursor: UUID | None = None
):
    return service.list_account_options(
        auth, case_id=caseId, limit=limit, cursor=cursor
    )
