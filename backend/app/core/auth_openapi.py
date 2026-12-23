from fastapi import FastAPI

_COOKIE_ONLY = {"login", "refreshSession", "logout"}
_PASSWORD_WRITES = {"changeOwnPassword", "createUser", "resetUserPassword"}
_COOKIE_HEADERS = {
    ("login", "200"): "RefreshCookieIssued",
    ("refreshSession", "200"): "RefreshCookieIssued",
    ("refreshSession", "401"): "RefreshCookieCleared",
    ("logout", "204"): "RefreshCookieCleared",
    ("changeOwnPassword", "204"): "RefreshCookieCleared",
}
_CONFLICTS = {
    "refreshSession": "SESSION_CONTEXT_CHANGED",
    "logout": "SESSION_CONTEXT_CHANGED",
    "createUser": "EMAIL_ALREADY_EXISTS",
    "updateUser": "LAST_ACTIVE_ADMIN",
    "lockUser": "LAST_ACTIVE_ADMIN",
    "createCase": "CASE_TARGET_INELIGIBLE",
    "grantCaseAccess": "CASE_TARGET_INELIGIBLE",
    "revokeCaseAccess": "CASE_TARGET_INELIGIBLE",
}
_CASE_OPERATIONS = {
    "listCases",
    "getCaseSummary",
    "createCase",
    "getCase",
    "listCaseMembers",
    "grantCaseAccess",
    "revokeCaseAccess",
    "listCaseAssignees",
    "listCaseMemberCandidates",
}
_DOCUMENT_OPERATIONS = {"uploadDocument", "readDocumentContent"}
_EXTRACTION_OPERATIONS = {"getExtraction", "processExtraction"}
_REPORT_OPERATIONS = {
    "getReportWorkspace",
    "generateReport",
    "listReportHistory",
    "getReportVersion",
    "exportReportVersion",
}
_DOCTOR_REPORT_OPERATIONS = {
    "issueConsultationJoinConfig",
    "beginConsultationZoomAuthorization",
    "createConsultation",
    "updateConsultationPreparation",
    "startConsultation",
    "saveConsultationOutcome",
    "completeConsultation",
    "listConsultations",
    "getConsultation",
    "exportConfirmedDoctorReport",
    "getDoctorReportWorkspace",
    "saveDoctorReportDraft",
    "confirmDoctorReport",
    "listConfirmedDoctorReports",
    "getConfirmedDoctorReport",
}
_XRAY_OPERATIONS = {
    "readXrayAnalysis",
    "processXrayAnalysis",
    "getCurrentXrayImage",
    "uploadXrayImage",
    "replaceCurrentXrayImage",
    "readXrayImageContent",
}
_XRAY_WRITE_ERRORS = {
    "400": ("INVALID_XRAY_UPLOAD_REQUEST", "XRAY_PA_CONFIRMATION_REQUIRED"),
    "413": ("XRAY_BODY_TOO_LARGE",),
    "415": ("UNSUPPORTED_MEDIA_TYPE", "UNSUPPORTED_XRAY_FORMAT"),
    "422": ("VALIDATION_ERROR", "INVALID_XRAY_IMAGE", "XRAY_PIXEL_LIMIT"),
}
_UPLOAD_ERRORS = {
    "400": ("VALIDATION_ERROR", "INVALID_FILENAME"),
    "409": ("DOCUMENT_ALREADY_EXISTS",),
    "413": ("PDF_TOO_LARGE",),
    "415": ("UNSUPPORTED_MEDIA_TYPE",),
    "422": ("INVALID_PDF", "ENCRYPTED_PDF", "INVALID_PAGE_COUNT"),
}
_HEADERS = {
    "NoStore": {"required": True, "schema": {"type": "string", "const": "no-store"}},
    "BearerChallenge": {
        "required": True,
        "schema": {"type": "string", "const": "Bearer"},
    },
    "RetryAfter": {"required": True, "schema": {"type": "integer", "minimum": 1}},
    "RefreshCookieIssued": {
        "required": True,
        "schema": {"type": "string"},
        "description": "refresh_token host-only, HttpOnly, SameSite=Strict, Path=/api/auth, "
        "Secure outside explicit HTTP loopback; Max-Age capped at absolute expiry.",
    },
    "RefreshCookieCleared": {
        "required": True,
        "schema": {"type": "string"},
        "description": "Clears refresh_token with Max-Age=0, host-only and Path=/api/auth.",
    },
}


def _parameter(name: str, *, required: bool = False, **schema):
    return {
        "name": name,
        "in": "header",
        "required": required,
        "schema": {"type": "string", **schema},
    }


def _error_codes(operation: str, method: str, status: str) -> tuple[str, ...]:
    if operation == "exportConfirmedDoctorReport" and status == "409":
        return ("CONFIRMED_EXPORT_CHANGED",)
    if operation == "exportConfirmedDoctorReport" and status == "503":
        return ("SERVICE_UNAVAILABLE", "REPORT_EXPORT_FAILED")
    if operation in _DOCTOR_REPORT_OPERATIONS:
        if status == "404":
            return ("NOT_FOUND",)
        if status == "503":
            return ("SERVICE_UNAVAILABLE",)
        if status == "409":
            return (
                "PARTIAL_REVIEW_REQUIRED",
                "DOCTOR_DRAFT_CHANGED",
                "CONSULTATION_CHANGED",
                "CONSULTATION_STATE_CONFLICT",
                "CONSULTATION_UNFINISHED_EXISTS",
                "ZOOM_MEETING_NOT_READY",
                "ZOOM_MEETING_NOT_CONFIGURED",
                "ZOOM_HOST_AUTH_REQUIRED",
                "CONFIRMED_CURRENT_CHANGED",
                "DOCTOR_REPORT_SOURCE_STALE",
                "IDEMPOTENCY_KEY_CONFLICT",
            )
    if operation == "exportReportVersion":
        if status == "409":
            return ("REPORT_EXPORT_CHANGED",)
        if status == "503":
            return ("SERVICE_UNAVAILABLE", "REPORT_EXPORT_FAILED")
    if operation in _REPORT_OPERATIONS:
        if status == "404":
            return ("NOT_FOUND",)
        if status == "503":
            return ("SERVICE_UNAVAILABLE", "REPORT_UNAVAILABLE")
        if status == "409":
            return (
                "REPORT_SOURCE_CHANGED",
                "REPORT_CURRENT_CHANGED",
                "REPORT_NO_VALID_SOURCE",
            )
    if operation in _XRAY_OPERATIONS:
        if status == "404":
            return ("NOT_FOUND",)
        if status == "503":
            return ("SERVICE_UNAVAILABLE", "STORAGE_UNAVAILABLE")
        if operation == "processXrayAnalysis":
            if status == "409":
                return ("ANALYSIS_RETRY_REQUIRED", "ANALYSIS_RETRY_NOT_ALLOWED")
            if status == "415":
                return _XRAY_WRITE_ERRORS["415"]
        elif method != "get" and status in _XRAY_WRITE_ERRORS:
            return _XRAY_WRITE_ERRORS[status]
        if status == "409":
            return (
                ("XRAY_IMAGE_EXISTS",)
                if method == "post"
                else ("REPLACE_NOT_ALLOWED", "XRAY_DUPLICATE")
            )
    if operation == "uploadDocument" and status in _UPLOAD_ERRORS:
        return _UPLOAD_ERRORS[status]
    if operation in _DOCUMENT_OPERATIONS and status == "503":
        return ("SERVICE_UNAVAILABLE", "STORAGE_UNAVAILABLE")
    if operation == "processExtraction" and status == "403":
        return (
            "ACCESS_DENIED",
            "PASSWORD_CHANGE_REQUIRED",
            "CSRF_REJECTED",
            "EXTRACTION_NOT_ALLOWED",
        )
    if operation == "processExtraction" and status == "409":
        return ("EXTRACTION_BUSY", "EXTRACTION_STALE")
    if operation == "processExtraction" and status == "422":
        return ("VALIDATION_ERROR", "UNSUPPORTED_DOCUMENT")
    if operation == "processExtraction" and status == "500":
        return ("INTERNAL_ERROR", "INVALID_EXTRACTION", "UNVERIFIED_SOURCE")
    if operation == "processExtraction" and status == "503":
        return (
            "SERVICE_UNAVAILABLE",
            "STORAGE_UNAVAILABLE",
            "EXTRACTION_UNAVAILABLE",
            "EXTRACTION_TIMEOUT",
            "EXTRACTION_CONFIG",
            "EXTRACTION_QUOTA",
        )
    if status == "401":
        return (
            {
                "login": "INVALID_CREDENTIALS",
                "refreshSession": "SESSION_UNAVAILABLE",
            }.get(operation, "AUTHENTICATION_REQUIRED"),
        )
    if status == "403":
        if operation in _COOKIE_ONLY:
            return ("CSRF_REJECTED",)
        codes = ("ACCESS_DENIED", "PASSWORD_CHANGE_REQUIRED")
        return codes if method == "get" else (*codes, "CSRF_REJECTED")
    if status == "409":
        return (_CONFLICTS[operation],)
    if status == "422":
        return (
            ("VALIDATION_ERROR", "PASSWORD_WEAK")
            if operation in _PASSWORD_WRITES
            else ("VALIDATION_ERROR",)
        )
    if (
        operation in (_CASE_OPERATIONS | _DOCUMENT_OPERATIONS | _EXTRACTION_OPERATIONS)
        and status == "404"
    ):
        return ("NOT_FOUND",)
    return (
        {
            "400": "CURRENT_PASSWORD_INVALID",
            "404": "USER_NOT_FOUND",
            "413": "LOGIN_BODY_TOO_LARGE",
            "429": "LOGIN_RATE_LIMITED",
            "500": "INTERNAL_ERROR",
            "503": "SERVICE_UNAVAILABLE",
        }[status],
    )


def _header_ref(name: str):
    return {"$ref": f"#/components/headers/{name}"}


def _describe_operation(method: str, operation: dict) -> None:
    name = operation["operationId"]
    parameters = operation.setdefault("parameters", [])
    if method != "get":
        parameters.extend(
            [
                _parameter("Origin", required=True),
                _parameter("X-CSRF-Protection", required=True, const="1"),
            ]
        )
    if name in {"refreshSession", "logout"}:
        parameters.append(_parameter("X-Expected-Session", format="uuid"))
    if name not in _COOKIE_ONLY:
        parameters.append(_parameter("X-User-Activity", const="1"))

    for status, response in operation["responses"].items():
        headers = response.setdefault("headers", {})
        headers["Cache-Control"] = _header_ref("NoStore")
        if cookie := _COOKIE_HEADERS.get((name, status)):
            headers["Set-Cookie"] = _header_ref(cookie)
        if status == "401" and name not in _COOKIE_ONLY:
            headers["WWW-Authenticate"] = _header_ref("BearerChallenge")
        if status == "429":
            headers["Retry-After"] = _header_ref("RetryAfter")
        if int(status) >= 400:
            codes = _error_codes(name, method, status)
            constraints = (
                {"const": codes[0]} if len(codes) == 1 else {"enum": list(codes)}
            )
            response["content"]["application/json"]["schema"] = {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "code": {"type": "string", **constraints},
                    "message": {"type": "string"},
                },
                "required": ["code", "message"],
            }


def install_auth_openapi(app: FastAPI) -> None:
    """Describe security-layer features that do not appear in route signatures."""
    generate = app.openapi

    def openapi():
        if app.openapi_schema is not None:
            return app.openapi_schema
        document = generate()
        document["components"].setdefault("headers", {}).update(_HEADERS)
        for path, operations in document["paths"].items():
            for method in ("get", "post", "patch", "put", "delete"):
                operation = operations.get(method)
                if operation and (
                    path.startswith(("/api/auth/", "/api/admin/"))
                    or operation["operationId"]
                    in (
                        _CASE_OPERATIONS
                        | _DOCUMENT_OPERATIONS
                        | _EXTRACTION_OPERATIONS
                        | _XRAY_OPERATIONS
                        | _REPORT_OPERATIONS
                        | _DOCTOR_REPORT_OPERATIONS
                    )
                ):
                    _describe_operation(method, operation)
        return document

    app.openapi = openapi
