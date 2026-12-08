"""Server managed Zoom meeting bindings."""

import json
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hmac import compare_digest
from secrets import token_urlsafe
from threading import Lock
from uuid import UUID

from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from app.db.consultation_models import Consultation, ConsultationMeeting
from app.modules.audit.service import AuditWriteError, warn_audit_failure, write_audit
from app.modules.authorization.dependencies import RequestAuthorization, Role
from app.modules.cases.authorization import authorized_case_mutation
from app.modules.consultations.authorization import (
    authorized_consultation_mutation,
    require_origin_csrf,
)
from app.modules.consultations.mock_zoom_adapter import MockZoomAdapter
from app.modules.consultations.schemas import (
    ZoomHostAuthorizationStart,
    ZoomHostJoin,
    ZoomLinkJoin,
    ZoomParticipantJoin,
)
from app.modules.consultations.zoom_adapter import ZoomAdapterProtocol, ZoomZak
from app.modules.consultations.zoom_oauth import (
    ZoomAdapter,
    callback_uri,
    zoom_adapter_mode,
)

_MEETINGS = ConsultationMeeting.__table__


def _room(alias, host_id):
    try:
        rooms = json.loads(os.environ.get("ZOOM_ROOM_REGISTRY_JSON", "{}"))
        room = rooms[alias]
        if UUID(room["doctorId"]) != host_id:
            raise ValueError
        if not re.fullmatch(r"[0-9]{9,11}", room["meetingNumber"]):
            raise ValueError
        for key in ("accountId", "hostUserId"):
            if not isinstance(room[key], str) or not room[key].strip():
                raise ValueError
        if not isinstance(room["passcode"], str) or len(room["passcode"]) > 128:
            raise ValueError
        return room
    except (KeyError, TypeError, ValueError, AttributeError):
        raise HTTPException(409, "ZOOM_MEETING_NOT_CONFIGURED") from None


def _binding(connection, consultation):
    return (
        connection.execute(
            select(_MEETINGS).where(
                _MEETINGS.c.case_id == consultation["case_id"],
                _MEETINGS.c.consultation_id == consultation["id"],
            )
        )
        .mappings()
        .one_or_none()
    )


def bind_room(connection, consultation, alias, host_id):
    room = _room(alias, host_id)
    existing = _binding(connection, consultation)
    values = dict(
        provider="ZOOM",
        meeting_key=alias,
        provider_meeting_number=room["meetingNumber"],
        provider_account_id=room["accountId"],
        provider_host_user_id=room["hostUserId"],
        binding_revision=existing["binding_revision"] + 1 if existing else 1,
        observation="UNKNOWN",
        observed_at=None,
    )
    connection.execute(
        insert(_MEETINGS)
        .values(
            case_id=consultation["case_id"],
            consultation_id=consultation["id"],
            **values,
        )
        .on_conflict_do_update(
            index_elements=[_MEETINGS.c.consultation_id], set_=values
        )
    )


def require_room(connection, consultation):
    binding = _binding(connection, consultation)
    if binding is None:
        raise HTTPException(409, "ZOOM_MEETING_NOT_READY")
    room = _room(binding["meeting_key"], consultation["host_doctor_id"])
    if (room["meetingNumber"], room["accountId"], room["hostUserId"]) != (
        binding["provider_meeting_number"],
        binding["provider_account_id"],
        binding["provider_host_user_id"],
    ):
        raise HTTPException(409, "ZOOM_MEETING_NOT_CONFIGURED")
    return binding, room


@dataclass(frozen=True, repr=False)
class PendingConsent:
    auth: RequestAuthorization
    case_id: UUID
    consultation_id: UUID
    binding: tuple
    cookie: str
    redirect_uri: str
    expires: datetime


_lock = Lock()
_pending: dict[str, PendingConsent] = {}
_grants: dict[tuple, ZoomZak] = {}
COOKIE = "zoom_callback"
adapter: ZoomAdapterProtocol | None = None


def _adapter() -> ZoomAdapterProtocol:
    if adapter is not None:
        return adapter
    if zoom_adapter_mode() == "mock":
        return MockZoomAdapter()
    return ZoomAdapter()


def _prune(now):
    for key in [key for key, item in _pending.items() if item.expires <= now]:
        del _pending[key]
    for key in [key for key, item in _grants.items() if item.expires_at <= now]:
        del _grants[key]


def _context(connection, actor, case, case_id, consultation_id, *, consent=False):
    consultations = Consultation.__table__
    row = (
        connection.execute(
            select(consultations).where(
                consultations.c.case_id == case_id,
                consultations.c.id == consultation_id,
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(404, "NOT_FOUND")
    if actor.role is not Role.DOCTOR:
        raise HTTPException(403, "ACCESS_DENIED")
    host = actor.user_id == row["host_doctor_id"]
    eligible_host = host and case["responsible_doctor_id"] == actor.user_id
    if (host or consent) and not eligible_host:
        raise HTTPException(403, "ACCESS_DENIED")
    states = {"PREPARING", "IN_PROGRESS"} if consent else {"IN_PROGRESS"}
    if row["state"] not in states:
        raise HTTPException(409, "CONSULTATION_STATE_CONFLICT")
    binding, room = require_room(connection, row)
    key = (
        actor.session_id,
        actor.user_id,
        case_id,
        consultation_id,
        binding["binding_revision"],
        binding["meeting_key"],
        binding["provider_meeting_number"],
        binding["provider_account_id"],
        binding["provider_host_user_id"],
    )
    return host, key, room


def begin(auth, request, case_id, consultation_id):
    now = datetime.now(UTC)
    state, cookie = token_urlsafe(32), token_urlsafe(32)
    with authorized_consultation_mutation(auth, request, case_id) as (mutation, access):
        _, key, _ = _context(
            mutation.connection,
            mutation.actor,
            access.case,
            case_id,
            consultation_id,
            consent=True,
        )
    uri = callback_uri()
    url = _adapter().authorization_url(state=state, redirect_uri=uri)
    expires = now + timedelta(minutes=5)
    with _lock:
        _prune(now)
        if len(_pending) >= 1024:
            raise HTTPException(503, "SERVICE_UNAVAILABLE")
        _pending[state] = PendingConsent(
            auth, case_id, consultation_id, key, cookie, uri, expires
        )
    return ZoomHostAuthorizationStart(authorizationUrl=url, expiresAt=expires), cookie


@contextmanager
def _recheck(pending):
    with authorized_case_mutation(pending.auth, pending.case_id) as (mutation, case):
        _, binding, _ = _context(
            mutation.connection,
            mutation.actor,
            case,
            pending.case_id,
            pending.consultation_id,
            consent=True,
        )
        if binding != pending.binding:
            raise HTTPException(403, "ACCESS_DENIED")
        yield binding


def complete_callback(state, cookie, code, error):
    now = datetime.now(UTC)
    with _lock:
        _prune(now)
        pending = _pending.get(state)
        if (
            pending is None
            or not cookie
            or not re.fullmatch(r"[A-Za-z0-9_-]{43}", cookie)
            or not compare_digest(pending.cookie, cookie)
        ):
            raise HTTPException(400, "ZOOM_OAUTH_INVALID")
        del _pending[state]
    try:
        with _recheck(pending):
            pass
        if error is not None:
            return pending.case_id
        if not code:
            raise HTTPException(400, "ZOOM_OAUTH_INVALID")
        active_adapter = _adapter()
        token = active_adapter.exchange_authorization_code(
            code=SecretStr(code),
            redirect_uri=pending.redirect_uri,
        )
        if token.expires_at <= datetime.now(UTC) or not {
            "user:read:user",
            "user:read:zak",
        }.issubset(token.scopes):
            raise HTTPException(403, "ACCESS_DENIED")
        identity = active_adapter.get_identity(access_token=token.access_token)
        if (identity.account_id, identity.user_id) != pending.binding[-2:]:
            raise HTTPException(403, "ACCESS_DENIED")
        grant = active_adapter.get_zak(access_token=token.access_token)
        with _recheck(pending) as binding, _lock:
            now = datetime.now(UTC)
            _prune(now)
            if pending.expires <= now or grant.expires_at <= now:
                raise HTTPException(403, "ACCESS_DENIED")
            if len(_grants) >= 1024 and binding not in _grants:
                raise HTTPException(503, "SERVICE_UNAVAILABLE")
            _grants[binding] = grant
        return pending.case_id
    except HTTPException as exc:
        if exc.status_code in {401, 404, 409}:
            raise HTTPException(403, "ACCESS_DENIED") from None
        raise


_JOIN_DENIAL_REASONS = {
    "ACCESS_DENIED": 403,
    "CONSULTATION_STATE_CONFLICT": 409,
    "ZOOM_MEETING_NOT_READY": 409,
    "ZOOM_MEETING_NOT_CONFIGURED": 409,
    "ZOOM_HOST_AUTH_REQUIRED": 409,
}


@contextmanager
def _authorized_join(auth, request, case_id):
    require_origin_csrf(request)
    scope = None
    try:
        with authorized_case_mutation(auth, case_id) as (mutation, case):
            scope = (mutation.actor.user_id, case["id"])
            if mutation.actor.role is not Role.DOCTOR:
                raise HTTPException(403, "ACCESS_DENIED")
            yield mutation, case
    except HTTPException as error:
        if (
            scope is not None
            and isinstance(error.detail, str)
            and _JOIN_DENIAL_REASONS.get(error.detail) == error.status_code
        ):
            # The business transaction has rolled back and released its locks.
            actor_id, verified_case_id = scope
            try:
                with auth.service.engine.begin() as connection:
                    write_audit(
                        connection,
                        action="CONSULTATION_JOIN_DENIED",
                        outcome="DENIED",
                        occurred_at=auth.service.clock(),
                        actor_user_id=actor_id,
                        case_id=verified_case_id,
                        reason_code=error.detail,
                    )
            except (AuditWriteError, SQLAlchemyError):
                warn_audit_failure(action="CONSULTATION_JOIN_DENIED")
        raise


def issue_join(auth, request, case_id, consultation_id, payload):
    with _authorized_join(auth, request, case_id) as (mutation, case):
        actor = mutation.actor
        host, binding, room = _context(
            mutation.connection,
            actor,
            case,
            case_id,
            consultation_id,
        )
        number = room["meetingNumber"]
        now = datetime.now(UTC)
        active_adapter = _adapter()
        if payload.mode == "LINK":
            result = ZoomLinkJoin(
                mode="LINK",
                url=active_adapter.meeting_link(
                    meeting_number=number,
                    passcode=SecretStr(room["passcode"]),
                ),
            )
        else:
            expires = now + timedelta(minutes=30)
            if host:
                with _lock:
                    _prune(now)
                    zak = _grants.get(binding)
                if zak is None:
                    raise HTTPException(409, "ZOOM_HOST_AUTH_REQUIRED")
                signed = active_adapter.sign_host_meeting_sdk(
                    meeting_number=number,
                    zak=zak.value,
                    expires_at=expires,
                )
            else:
                signed = active_adapter.sign_participant_meeting_sdk(
                    meeting_number=number,
                    expires_at=expires,
                )
            fields = dict(
                mode="EMBEDDED",
                meetingNumber=number,
                signature=signed.value.get_secret_value(),
                passcode=room["passcode"],
                displayName=actor.display_name[:64],
                expiresAt=signed.expires_at,
            )
            result = (
                ZoomHostJoin(
                    **fields, actorRole="HOST", zak=zak.value.get_secret_value()
                )
                if host
                else ZoomParticipantJoin(**fields, actorRole="PARTICIPANT")
            )
        write_audit(
            mutation.connection,
            action="CONSULTATION_JOIN_ALLOWED",
            outcome="SUCCESS",
            occurred_at=auth.service.clock(),
            actor_user_id=actor.user_id,
            case_id=case_id,
        )
        auth.record_mutation_activity(mutation)
        return result
