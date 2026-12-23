import re
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.auth_config import AuthConfigurationError, load_auth_config

_MUTATIONS = {"POST", "PUT", "PATCH", "DELETE"}
_SESSION_PATHS = {"/api/auth/refresh", "/api/auth/logout"}
_MEDICAL_PREFIX = "/api/medical-record"
_ZOOM_CALLBACK = "/api/medical-record/consultations/zoom-oauth/callback"
_PROTECTED_PREFIXES = ("/api/auth", "/api/admin", _MEDICAL_PREFIX)
_UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.IGNORECASE)
_ERRORS = {
    "ZOOM_OAUTH_INVALID": (400, "The Zoom callback is invalid or expired."),
    "ZOOM_HOST_AUTH_REQUIRED": (409, "Authorize the Zoom host before joining."),
    "CONSULTATION_CHANGED": (409, "Reload the current consultation."),
    "CONSULTATION_STATE_CONFLICT": (
        409,
        "The consultation state does not allow this action.",
    ),
    "CONSULTATION_UNFINISHED_EXISTS": (
        409,
        "An unfinished consultation already exists.",
    ),
    "ZOOM_MEETING_NOT_READY": (409, "Link a meeting before proceeding."),
    "ZOOM_MEETING_NOT_CONFIGURED": (409, "The meeting configuration is unavailable."),
    "VALIDATION_ERROR": (422, "Invalid request."),
    "CSRF_REJECTED": (403, "Request origin could not be verified."),
    "AUTHENTICATION_REQUIRED": (401, "Authentication is required."),
    "INVALID_CREDENTIALS": (401, "Invalid credentials."),
    "SESSION_UNAVAILABLE": (401, "Session is unavailable."),
    "ACCESS_DENIED": (403, "Access is forbidden."),
    "PASSWORD_CHANGE_REQUIRED": (403, "Password change is required."),
    "USER_NOT_FOUND": (404, "Account not found."),
    "SESSION_CONTEXT_CHANGED": (409, "Session context changed."),
    "EMAIL_ALREADY_EXISTS": (409, "Email already exists."),
    "CASE_TARGET_INELIGIBLE": (409, "Account is not eligible for this operation."),
    "DOCUMENT_ALREADY_EXISTS": (409, "This case already has a document."),
    "INVALID_XRAY_UPLOAD_REQUEST": (400, "Invalid X-ray upload request."),
    "XRAY_PA_CONFIRMATION_REQUIRED": (400, "PA confirmation is required."),
    "XRAY_IMAGE_EXISTS": (409, "This case already has an X-ray image."),
    "REPLACE_NOT_ALLOWED": (409, "This X-ray image cannot be replaced."),
    "XRAY_DUPLICATE": (409, "This X-ray image is already current."),
    "XRAY_BODY_TOO_LARGE": (413, "The X-ray upload is too large."),
    "UNSUPPORTED_XRAY_FORMAT": (415, "Unsupported X-ray image format."),
    "INVALID_XRAY_IMAGE": (422, "Invalid X-ray image."),
    "XRAY_PIXEL_LIMIT": (422, "The X-ray image exceeds the pixel limit."),
    "ANALYSIS_RETRY_REQUIRED": (409, "Use retry to run this analysis again."),
    "ANALYSIS_RETRY_NOT_ALLOWED": (409, "This analysis cannot be retried."),
    "INVALID_FILENAME": (400, "Invalid filename."),
    "PDF_TOO_LARGE": (413, "The PDF is too large."),
    "UNSUPPORTED_MEDIA_TYPE": (415, "Expected an uncompressed PDF."),
    "INVALID_PDF": (422, "Invalid PDF."),
    "ENCRYPTED_PDF": (422, "Encrypted PDFs are not accepted."),
    "INVALID_PAGE_COUNT": (422, "The PDF must have at least one page."),
    "STORAGE_UNAVAILABLE": (503, "Document storage is unavailable."),
    "EXTRACTION_UNAVAILABLE": (503, "Extraction service is unavailable."),
    "EXTRACTION_TIMEOUT": (503, "Extraction timed out."),
    "EXTRACTION_CONFIG": (503, "Extraction configuration is invalid."),
    "EXTRACTION_QUOTA": (503, "Extraction quota exceeded."),
    "EXTRACTION_NOT_ALLOWED": (403, "Document is not approved for cloud extraction."),
    "EXTRACTION_BUSY": (409, "Extraction is already in progress for this document."),
    "EXTRACTION_STALE": (
        409,
        "Document state changed during extraction. Reload and retry.",
    ),
    "UNSUPPORTED_DOCUMENT": (422, "Document format or layout is not supported."),
    "UNVERIFIED_SOURCE": (
        500,
        "Extracted claims could not be verified against the source document.",
    ),
    "INVALID_EXTRACTION": (500, "Extraction result is invalid."),
    "LAST_ACTIVE_ADMIN": (409, "An active administrator is required."),
    "CURRENT_PASSWORD_INVALID": (400, "Current password is invalid."),
    "PASSWORD_WEAK": (422, "Password does not meet policy."),
    "LOGIN_BODY_TOO_LARGE": (413, "Request body is too large."),
    "LOGIN_RATE_LIMITED": (429, "Try again later."),
    "SERVICE_UNAVAILABLE": (503, "Service is unavailable."),
    "INTERNAL_ERROR": (500, "Internal server error."),
    "REPORT_SOURCE_CHANGED": (409, "Report sources changed. Reload the workspace."),
    "REPORT_CURRENT_CHANGED": (
        409,
        "The current report changed. Reload the workspace.",
    ),
    "REPORT_NO_VALID_SOURCE": (409, "A valid source is required to generate a report."),
    "REPORT_EXPORT_CHANGED": (409, "Report export context changed. Reload the report."),
    "REPORT_UNAVAILABLE": (503, "The report is temporarily unavailable."),
    "REPORT_EXPORT_FAILED": (503, "The report could not be exported."),
    "CONFIRMED_EXPORT_CHANGED": (
        409,
        "Confirmed report export context changed. Reload the report.",
    ),
    "PARTIAL_REVIEW_REQUIRED": (
        409,
        "Review the incomplete record and save a note before confirmation.",
    ),
    "DOCTOR_DRAFT_CHANGED": (409, "The doctor draft changed. Reload the workspace."),
    "CONFIRMED_CURRENT_CHANGED": (
        409,
        "The current confirmed report changed. Reload the workspace.",
    ),
    "DOCTOR_REPORT_SOURCE_STALE": (
        409,
        "The AI report or its source changed. Review the current source.",
    ),
    "IDEMPOTENCY_KEY_CONFLICT": (
        409,
        "This idempotency key was already used for a different request.",
    ),
    "NOT_FOUND": (404, "Resource not found."),
    "METHOD_NOT_ALLOWED": (405, "Method not allowed."),
}
_STATUS_CODES = {
    401: "AUTHENTICATION_REQUIRED",
    403: "ACCESS_DENIED",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    422: "VALIDATION_ERROR",
}


def _auth_path(path: str) -> bool:
    return any(
        path == prefix or path.startswith(f"{prefix}/")
        for prefix in _PROTECTED_PREFIXES
    )


def auth_error(code: str, *, retry_after: int | None = None) -> JSONResponse:
    status, message = _ERRORS[code]
    headers = {"Cache-Control": "no-store"}
    if code == "AUTHENTICATION_REQUIRED":
        headers["WWW-Authenticate"] = "Bearer"
    if (
        code == "LOGIN_RATE_LIMITED"
        and isinstance(retry_after, int)
        and retry_after > 0
    ):
        headers["Retry-After"] = str(retry_after)
    return JSONResponse({"code": code, "message": message}, status, headers)


def _expected_session(headers: Headers) -> UUID | None:
    values = headers.getlist("x-expected-session")
    if not values:
        return None
    if len(values) != 1 or not _UUID.fullmatch(values[0]):
        raise HTTPException(422)
    return UUID(values[0])


def require_session_context(request: Request, *authenticated_sessions: UUID) -> None:
    """Check verified credentials before rotation or revocation."""
    expected = request.state.expected_session
    sessions = set(authenticated_sessions)
    if len(sessions) > 1 or (
        sessions and expected is not None and expected not in sessions
    ):
        raise HTTPException(409, detail="SESSION_CONTEXT_CHANGED")


class AuthHTTPMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not _auth_path(scope["path"]):
            await self.app(scope, receive, send)
            return

        started = False

        async def no_store(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                if scope["path"].rstrip("/") == _ZOOM_CALLBACK:
                    headers["Referrer-Policy"] = "no-referrer"
            await send(message)

        try:
            request = Request(scope)
            if (
                scope["path"] != _ZOOM_CALLBACK
                and scope["path"].rstrip("/") == _ZOOM_CALLBACK
            ):
                await auth_error("ZOOM_OAUTH_INVALID")(scope, receive, no_store)
                return
            if request.method in _MUTATIONS:
                config = getattr(request.app.state, "auth_config", None)
                if config is None:
                    config = load_auth_config()
                if request.headers.getlist("origin") != [
                    config.origin
                ] or request.headers.getlist("x-csrf-protection") != ["1"]:
                    await auth_error("CSRF_REJECTED")(scope, receive, no_store)
                    return
            if (
                request.method == "POST"
                and request.url.path.rstrip("/") in _SESSION_PATHS
            ):
                request.state.expected_session = _expected_session(request.headers)
            await self.app(scope, receive, no_store)
        except HTTPException as error:
            if started:
                raise
            await _safe_http_error(error)(scope, receive, no_store)
        except (AuthConfigurationError, SQLAlchemyError):
            if started:
                raise
            await auth_error("SERVICE_UNAVAILABLE")(scope, receive, no_store)
        except Exception:
            if started:
                raise RuntimeError("Auth response interrupted") from None
            path = scope["path"]
            code = (
                "INTERNAL_ERROR"
                if path == _MEDICAL_PREFIX or path.startswith(f"{_MEDICAL_PREFIX}/")
                else "SERVICE_UNAVAILABLE"
            )
            await auth_error(code)(scope, receive, no_store)


def _safe_http_error(error: HTTPException) -> JSONResponse:
    detail = error.detail
    if (
        isinstance(detail, str)
        and detail in _ERRORS
        and _ERRORS[detail][0] == error.status_code
    ):
        return auth_error(detail)
    return auth_error(_STATUS_CODES.get(error.status_code, "SERVICE_UNAVAILABLE"))


def install_auth_http(app: FastAPI) -> None:
    app.add_middleware(AuthHTTPMiddleware)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError):
        if _auth_path(request.scope["path"]):
            return auth_error("VALIDATION_ERROR")
        return await request_validation_exception_handler(request, error)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException):
        path = request.scope["path"]
        if _auth_path(path):
            if re.match(r"^/api/medical-record/cases/[^/]+/xray(?:/|$)", path):
                if (
                    error.status_code == 415
                    and error.detail == "UNSUPPORTED_MEDIA_TYPE"
                ):
                    return JSONResponse(
                        {
                            "code": "UNSUPPORTED_MEDIA_TYPE",
                            "message": (
                                "Expected a JSON analysis request."
                                if path.endswith("/analysis")
                                else "Expected an uncompressed binary upload."
                            ),
                        },
                        status_code=415,
                        headers={"Cache-Control": "no-store"},
                    )
                if error.status_code == 503 and error.detail == "STORAGE_UNAVAILABLE":
                    return JSONResponse(
                        {
                            "code": "STORAGE_UNAVAILABLE",
                            "message": "X-ray storage is unavailable.",
                        },
                        status_code=503,
                        headers={"Cache-Control": "no-store"},
                    )
            return _safe_http_error(error)
        return await http_exception_handler(request, error)
