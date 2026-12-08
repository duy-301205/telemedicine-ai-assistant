import ctypes
import logging
import os
import re
from ctypes import wintypes
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from app.db.auth_models import AuditLog

AUDIT_RETENTION = timedelta(days=90)

ACTIONS = frozenset(
    {
        "LOGIN",
        "LOGIN_RATE_LIMITED",
        "REFRESH",
        "LOGOUT",
        "SESSION_REVOKED",
        "PASSWORD_CHANGED",
        "PASSWORD_RESET",
        "BOOTSTRAP",
        "USER_CREATED",
        "USER_UPDATED",
        "ROLE_CHANGED",
        "USER_LOCKED",
        "USER_UNLOCKED",
        "ACCESS_DENIED",
        "CASE_CREATED",
        "CASE_ACCESS_GRANTED",
        "CASE_ACCESS_REVOKED",
    }
)
XRAY_ACTIONS = frozenset(
    {"XRAY_UPLOAD", "XRAY_REPLACE", "XRAY_CONTENT_READ", "XRAY_ANALYZE", "XRAY_RETRY"}
)
REPORT_ACTIONS = frozenset(
    {"REPORT_GENERATE", "REPORT_REGENERATE", "REPORT_EXPORT", "REPORT_ACCESS_DENIED"}
)
CONSULTATION_ACTIONS = frozenset(
    {
        "DOCTOR_REPORT_DRAFT_SAVED",
        "DOCTOR_REPORT_CONFIRMED",
        "DOCTOR_REPORT_EXPORTED",
        "CONSULTATION_CREATED",
        "CONSULTATION_LINKED",
        "CONSULTATION_STARTED",
        "CONSULTATION_JOIN_ALLOWED",
        "CONSULTATION_JOIN_DENIED",
        "CONSULTATION_OUTCOME_SAVED",
        "CONSULTATION_COMPLETED",
    }
)
OUTCOMES = frozenset({"SUCCESS", "FAILURE", "DENIED"})
_JOIN_REASONS = frozenset(
    {
        "ACCESS_DENIED",
        "CONSULTATION_STATE_CONFLICT",
        "ZOOM_MEETING_NOT_READY",
        "ZOOM_MEETING_NOT_CONFIGURED",
        "ZOOM_HOST_AUTH_REQUIRED",
    }
)
REASONS = frozenset(
    {
        "INVALID_CREDENTIALS",
        "LOGIN_RATE_LIMITED",
        "LOGIN_BODY_TOO_LARGE",
        "SESSION_UNAVAILABLE",
        "SESSION_CONTEXT_CHANGED",
        "ACCESS_DENIED",
        "AUTHENTICATION_REQUIRED",
        "PASSWORD_CHANGE_REQUIRED",
        "CSRF_REJECTED",
        "VALIDATION_ERROR",
        "PASSWORD_WEAK",
        "CURRENT_PASSWORD_INVALID",
        "USER_NOT_FOUND",
        "EMAIL_ALREADY_EXISTS",
        "LAST_ACTIVE_ADMIN",
        "SERVICE_UNAVAILABLE",
        "REFRESH_REUSE",
        "ALREADY_BOOTSTRAPPED",
    }
)
_LOGGER = logging.getLogger(__name__)


class AuditWriteError(RuntimeError):
    def __init__(self, *, connection_invalidated: bool = False) -> None:
        self.connection_invalidated = connection_invalidated
        super().__init__("Audit write failed")


def _windows_effective_sid() -> str | None:
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = wintypes.HANDLE
    dword = wintypes.DWORD
    pointer = ctypes.c_void_p
    token = handle()
    signatures = (
        (kernel.GetCurrentThread, (), handle),
        (kernel.GetCurrentProcess, (), handle),
        (kernel.CloseHandle, (handle,), wintypes.BOOL),
        (kernel.LocalFree, (pointer,), pointer),
        (
            advapi.OpenThreadToken,
            (handle, dword, wintypes.BOOL, ctypes.POINTER(handle)),
            wintypes.BOOL,
        ),
        (
            advapi.OpenProcessToken,
            (handle, dword, ctypes.POINTER(handle)),
            wintypes.BOOL,
        ),
        (
            advapi.GetTokenInformation,
            (handle, dword, pointer, dword, ctypes.POINTER(dword)),
            wintypes.BOOL,
        ),
        (
            advapi.ConvertSidToStringSidW,
            (pointer, ctypes.POINTER(wintypes.LPWSTR)),
            wintypes.BOOL,
        ),
    )
    for function, args, result in signatures:
        function.argtypes = args
        function.restype = result
    token_query = 0x0008
    if not advapi.OpenThreadToken(
        kernel.GetCurrentThread(), token_query, True, ctypes.byref(token)
    ):
        if ctypes.get_last_error() != 1008:
            return None
        if not advapi.OpenProcessToken(
            kernel.GetCurrentProcess(), token_query, ctypes.byref(token)
        ):
            return None
    try:
        size = dword()
        advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))
        if size.value < ctypes.sizeof(pointer):
            return None
        data = ctypes.create_string_buffer(size.value)
        if not advapi.GetTokenInformation(token, 1, data, size, ctypes.byref(size)):
            return None
        # TOKEN_USER starts with the SID pointer in SID_AND_ATTRIBUTES.
        sid = ctypes.cast(data, ctypes.POINTER(pointer))[0]
        value = wintypes.LPWSTR()
        if not sid or not advapi.ConvertSidToStringSidW(sid, ctypes.byref(value)):
            return None
        try:
            return value.value
        finally:
            kernel.LocalFree(ctypes.cast(value, pointer))
    finally:
        kernel.CloseHandle(token)


def resolve_operator_ref() -> str | None:
    try:
        if os.name == "nt":
            sid = _windows_effective_sid()
            if sid and re.fullmatch(r"S-[0-9]+(?:-[0-9]+)+", sid) and len(sid) <= 180:
                return f"windows-sid:{sid}"
        elif os.name == "posix":
            uid = os.geteuid()
            if uid >= 0:
                return f"posix-euid:{uid}"
    except (AttributeError, OSError, ValueError):
        pass
    return None


def write_audit(
    connection: Connection,
    *,
    action: str,
    outcome: str,
    occurred_at: datetime,
    actor_kind: str = "USER",
    actor_user_id: UUID | None = None,
    target_user_id: UUID | None = None,
    reason_code: str | None = None,
    case_id: UUID | None = None,
    xray_image_id: UUID | None = None,
    previous_xray_image_id: UUID | None = None,
    report_version_id: UUID | None = None,
) -> UUID:
    """Execute one insert inside the caller's transaction or savepoint."""
    if not connection.in_transaction():
        raise AuditWriteError()
    if (
        action not in ACTIONS | XRAY_ACTIONS | REPORT_ACTIONS | CONSULTATION_ACTIONS
        or outcome not in OUTCOMES
        or actor_kind not in {"USER", "OPERATOR", "SYSTEM"}
        or (actor_kind != "USER" and actor_user_id is not None)
        or (
            reason_code is not None
            and reason_code
            not in (_JOIN_REASONS if action == "CONSULTATION_JOIN_DENIED" else REASONS)
        )
        or occurred_at.utcoffset() is None
    ):
        raise AuditWriteError()
    refs = {}
    if action in XRAY_ACTIONS:
        refs.update(
            case_id=case_id,
            xray_image_id=xray_image_id,
            previous_xray_image_id=previous_xray_image_id,
        )
    elif xray_image_id is not None or previous_xray_image_id is not None:
        raise AuditWriteError()
    if action in REPORT_ACTIONS:
        refs.update(case_id=case_id, report_version_id=report_version_id)
    elif report_version_id is not None:
        raise AuditWriteError()
    if action in CONSULTATION_ACTIONS:
        if case_id is None:
            raise AuditWriteError()
        refs["case_id"] = case_id
    if case_id is not None and action not in (
        XRAY_ACTIONS | REPORT_ACTIONS | CONSULTATION_ACTIONS
    ):
        raise AuditWriteError()
    event_id = uuid4()
    try:
        connection.execute(
            AuditLog.__table__.insert().values(
                id=event_id,
                action=action,
                outcome=outcome,
                occurred_at=occurred_at,
                actor_kind=actor_kind,
                actor_user_id=actor_user_id,
                target_user_id=target_user_id,
                operator_ref=resolve_operator_ref()
                if actor_kind == "OPERATOR"
                else None,
                reason_code=reason_code,
                **refs,
            )
        )
    except SQLAlchemyError as error:
        raise AuditWriteError(
            connection_invalidated=isinstance(error, DBAPIError)
            and error.connection_invalidated,
        ) from None
    return event_id


def warn_audit_failure(*, action: str, revocation_committed: bool = False) -> None:
    """Report a fixed operational event after the caller resolves its transaction."""
    _LOGGER.warning(
        "AUTH_AUDIT_WRITE_FAILED",
        extra={
            "correlation_id": str(uuid4()),
            "audit_action": action
            if action in ACTIONS | XRAY_ACTIONS | REPORT_ACTIONS | CONSULTATION_ACTIONS
            else "UNKNOWN",
            "revocation_committed": revocation_committed,
        },
    )
