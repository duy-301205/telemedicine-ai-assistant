"""Deterministic in-memory Mock Zoom adapter for CI and real-stack E2E tests.

This adapter implements ``ZoomAdapterProtocol`` without any external network
calls or real Zoom Marketplace credentials. It MUST only be selected when
``ZOOM_ADAPTER_MODE=mock`` is explicitly configured.
"""

import os
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import jwt
from pydantic import SecretStr
from starlette.exceptions import HTTPException

from app.modules.consultations.zoom_adapter import (
    OAuthTokenGrant,
    ZoomAdapterProtocol,
    ZoomIdentity,
    ZoomSDKSignature,
    ZoomZak,
)

_MOCK_SDK_KEY = "mock-zoom-sdk-key"
_MOCK_SDK_SECRET = "mock-zoom-sdk-secret-do-not-use-in-live"


class MockZoomAdapter(ZoomAdapterProtocol):
    """Deterministic Zoom provider double with configurable failure modes."""

    def __init__(
        self,
        *,
        user_id: str | None = None,
        account_id: str | None = None,
        scopes: tuple[str, ...] = ("user:read:user", "user:read:zak"),
        token_ttl_seconds: int = 3600,
        zak_ttl_seconds: int = 300,
        failure_mode: str | None = None,
    ) -> None:
        self.user_id = user_id or os.environ.get(
            "ZOOM_MOCK_HOST_USER_ID", "zoom-host-1"
        )
        self.account_id = account_id or os.environ.get(
            "ZOOM_MOCK_ACCOUNT_ID", "zoom-acc-1"
        )
        self.scopes = scopes
        self.token_ttl_seconds = token_ttl_seconds
        self.zak_ttl_seconds = zak_ttl_seconds
        self.failure_mode = failure_mode
        self.calls: list[str] = []

    def authorization_url(self, *, state: str, redirect_uri: str) -> str:
        self.calls.append("authorization_url")
        query = urlencode(
            {
                "response_type": "code",
                "client_id": "mock-zoom-oauth-client",
                "redirect_uri": redirect_uri,
                "state": state,
            }
        )
        return f"https://zoom.us/oauth/authorize?{query}"

    def exchange_authorization_code(
        self, *, code: SecretStr, redirect_uri: str
    ) -> OAuthTokenGrant:
        self.calls.append("exchange_authorization_code")
        raw_code = code.get_secret_value()
        mode = self.failure_mode
        if mode in {"token_timeout", "token_malformed", "token_error"} or raw_code in {
            "mock-fail-token",
            "mock-timeout",
            "mock-malformed",
        }:
            raise HTTPException(503, "SERVICE_UNAVAILABLE")

        scopes = self.scopes
        if mode == "missing_scope" or raw_code == "mock-missing-scope":
            scopes = ("user:read:user",)

        ttl = -10 if mode == "expired_token" else self.token_ttl_seconds
        return OAuthTokenGrant(
            access_token=SecretStr(f"mock-access-{raw_code}"),
            expires_at=datetime.now(UTC) + timedelta(seconds=ttl),
            scopes=scopes,
        )

    def get_identity(self, *, access_token: SecretStr) -> ZoomIdentity:
        self.calls.append("get_identity")
        if self.failure_mode in {"identity_error", "identity_timeout"}:
            raise HTTPException(503, "SERVICE_UNAVAILABLE")
        if self.failure_mode == "mismatch_user":
            return ZoomIdentity(
                user_id=f"{self.user_id}-mismatch",
                account_id=self.account_id,
            )
        if self.failure_mode == "mismatch_account":
            return ZoomIdentity(
                user_id=self.user_id,
                account_id=f"{self.account_id}-mismatch",
            )
        return ZoomIdentity(user_id=self.user_id, account_id=self.account_id)

    def get_zak(self, *, access_token: SecretStr) -> ZoomZak:
        self.calls.append("get_zak")
        if self.failure_mode in {"zak_error", "zak_timeout"}:
            raise HTTPException(503, "SERVICE_UNAVAILABLE")
        token_hint = access_token.get_secret_value()[-8:]
        return ZoomZak(
            value=SecretStr(f"mock-zak-{token_hint}"),
            expires_at=datetime.now(UTC) + timedelta(seconds=self.zak_ttl_seconds),
        )

    def _sign(
        self, meeting_number: str, role: int, expires_at: datetime
    ) -> ZoomSDKSignature:
        now = datetime.now(UTC)
        issued = int(now.timestamp()) - 30
        expires = int(expires_at.timestamp())
        if (
            not re.fullmatch(r"[0-9]{9,11}", meeting_number)
            or not 1800 <= expires - issued <= 172800
        ):
            raise HTTPException(503, "SERVICE_UNAVAILABLE")
        key = os.environ.get("ZOOM_SDK_CLIENT_ID") or _MOCK_SDK_KEY
        secret = os.environ.get("ZOOM_SDK_CLIENT_SECRET") or _MOCK_SDK_SECRET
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
            secret,
            algorithm="HS256",
        )
        return ZoomSDKSignature(
            SecretStr(signature), datetime.fromtimestamp(expires, UTC)
        )

    def sign_host_meeting_sdk(
        self,
        *,
        meeting_number: str,
        zak: SecretStr,
        expires_at: datetime,
    ) -> ZoomSDKSignature:
        self.calls.append("sign_host_meeting_sdk")
        if not zak.get_secret_value():
            raise HTTPException(409, "ZOOM_HOST_AUTH_REQUIRED")
        return self._sign(meeting_number, 1, expires_at)

    def sign_participant_meeting_sdk(
        self, *, meeting_number: str, expires_at: datetime
    ) -> ZoomSDKSignature:
        self.calls.append("sign_participant_meeting_sdk")
        return self._sign(meeting_number, 0, expires_at)

    def meeting_link(self, *, meeting_number: str, passcode: SecretStr) -> str:
        self.calls.append("meeting_link")
        if not re.fullmatch(r"[0-9]{9,11}", meeting_number):
            raise HTTPException(503, "SERVICE_UNAVAILABLE")
        return f"https://zoom.us/j/{meeting_number}"


__all__ = ["MockZoomAdapter"]
