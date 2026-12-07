"""Confidential Zoom OAuth transport and Meeting SDK signatures."""

import json
import os
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
from pydantic import SecretStr
from starlette.exceptions import HTTPException

from app.modules.consultations.zoom_adapter import (
    OAuthTokenGrant,
    ZoomIdentity,
    ZoomSDKSignature,
    ZoomZak,
)

CALLBACK_PATH = "/api/medical-record/consultations/zoom-oauth/callback"


def zoom_adapter_mode() -> str:
    mode = os.environ.get("ZOOM_ADAPTER_MODE", "live").strip().lower()
    if mode in {"live", "mock"}:
        return mode
    raise HTTPException(503, "SERVICE_UNAVAILABLE")


def callback_uri():
    mode = zoom_adapter_mode()
    value = os.environ.get("ZOOM_OAUTH_REDIRECT_URI", "")
    allow_loopback_http = (
        mode == "mock" and os.environ.get("AUTH_ALLOW_HTTP_LOOPBACK") == "1"
    )
    try:
        url = urlsplit(value)
        scheme_ok = url.scheme == "https" or (
            allow_loopback_http
            and url.scheme == "http"
            and url.hostname in {"127.0.0.1", "localhost"}
        )
        if (
            scheme_ok
            and url.hostname
            and not url.username
            and url.password is None
            and url.path == CALLBACK_PATH
            and not url.query
            and not url.fragment
        ):
            return value
    except ValueError:
        pass
    raise HTTPException(503, "SERVICE_UNAVAILABLE")


def _setting(name):
    value = os.environ.get(name)
    if not value:
        raise HTTPException(503, "SERVICE_UNAVAILABLE")
    return value


def _field(payload, name, limit):
    value = payload.get(name)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise HTTPException(503, "SERVICE_UNAVAILABLE")
    return value


class ZoomAdapter:
    def __init__(self, transport=None):
        self.transport = transport

    def _request(self, method, url, **kwargs):
        try:
            with (
                httpx.Client(
                    transport=self.transport,
                    follow_redirects=False,
                    timeout=5.0,
                    trust_env=False,
                ) as client,
                client.stream(method, url, **kwargs) as response,
            ):
                response.raise_for_status()
                content = bytearray()
                for chunk in response.iter_bytes():
                    content.extend(chunk)
                    if len(content) > 65536:
                        raise ValueError
                payload = json.loads(content)
                if isinstance(payload, dict):
                    return payload
        except (httpx.HTTPError, ValueError):
            pass
        raise HTTPException(503, "SERVICE_UNAVAILABLE") from None

    def authorization_url(self, *, state, redirect_uri):
        query = urlencode(
            {
                "response_type": "code",
                "client_id": _setting("ZOOM_OAUTH_CLIENT_ID"),
                "redirect_uri": redirect_uri,
                "state": state,
            }
        )
        return f"https://zoom.us/oauth/authorize?{query}"

    def exchange_authorization_code(self, *, code, redirect_uri):
        payload = self._request(
            "POST",
            "https://zoom.us/oauth/token",
            auth=(
                _setting("ZOOM_OAUTH_CLIENT_ID"),
                _setting("ZOOM_OAUTH_CLIENT_SECRET"),
            ),
            data={
                "grant_type": "authorization_code",
                "code": code.get_secret_value(),
                "redirect_uri": redirect_uri,
            },
        )
        ttl = payload.get("expires_in")
        if type(ttl) is not int or not 0 < ttl <= 86400:
            raise HTTPException(503, "SERVICE_UNAVAILABLE")
        return OAuthTokenGrant(
            access_token=SecretStr(_field(payload, "access_token", 8192)),
            expires_at=datetime.now(UTC) + timedelta(seconds=ttl),
            scopes=tuple(_field(payload, "scope", 4096).split()),
        )

    def get_identity(self, *, access_token):
        payload = self._request(
            "GET",
            "https://api.zoom.us/v2/users/me",
            headers={"Authorization": "Bearer " + access_token.get_secret_value()},
        )
        return ZoomIdentity(
            _field(payload, "id", 256), _field(payload, "account_id", 256)
        )

    def get_zak(self, *, access_token):
        payload = self._request(
            "GET",
            "https://api.zoom.us/v2/users/me/zak",
            headers={"Authorization": "Bearer " + access_token.get_secret_value()},
        )
        return ZoomZak(
            SecretStr(_field(payload, "token", 8192)),
            datetime.now(UTC) + timedelta(minutes=5),
        )

    def _sign(self, meeting_number, role, expires_at):
        now = datetime.now(UTC)
        issued = int(now.timestamp()) - 30
        expires = int(expires_at.timestamp())
        if (
            not re.fullmatch(r"[0-9]{9,11}", meeting_number)
            or not 1800 <= expires - issued <= 172800
        ):
            raise HTTPException(503, "SERVICE_UNAVAILABLE")
        key = _setting("ZOOM_SDK_CLIENT_ID")
        signature = jwt.encode(
            {
                "appKey": key,
                "sdkKey": key,
                "mn": meeting_number,
                "role": role,
                "iat": issued,
                "exp": expires,
                "tokenExp": expires,
            },
            _setting("ZOOM_SDK_CLIENT_SECRET"),
            algorithm="HS256",
        )
        return ZoomSDKSignature(
            SecretStr(signature), datetime.fromtimestamp(expires, UTC)
        )

    def sign_host_meeting_sdk(self, *, meeting_number, zak, expires_at):
        if not zak.get_secret_value():
            raise HTTPException(409, "ZOOM_HOST_AUTH_REQUIRED")
        return self._sign(meeting_number, 1, expires_at)

    def sign_participant_meeting_sdk(self, *, meeting_number, expires_at):
        return self._sign(meeting_number, 0, expires_at)

    def meeting_link(self, *, meeting_number, passcode):
        if not re.fullmatch(r"[0-9]{9,11}", meeting_number):
            raise HTTPException(503, "SERVICE_UNAVAILABLE")
        return f"https://zoom.us/j/{meeting_number}"
