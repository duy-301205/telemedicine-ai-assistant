"""Provider boundary for Mock/Real Zoom implementations.

This module defines values and protocols only; network/OAuth policy is owned by
later Feature 006 tasks. Secret-bearing values are excluded from representations.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from pydantic import SecretStr


@dataclass(frozen=True, slots=True)
class ZoomIdentity:
    user_id: str
    account_id: str


@dataclass(frozen=True, slots=True, repr=False)
class OAuthTokenGrant:
    access_token: SecretStr = field(repr=False)
    expires_at: datetime
    scopes: tuple[str, ...]
    refresh_token: SecretStr | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True, repr=False)
class ZoomZak:
    value: SecretStr = field(repr=False)
    expires_at: datetime


@dataclass(frozen=True, slots=True, repr=False)
class ZoomSDKSignature:
    value: SecretStr = field(repr=False)
    expires_at: datetime


class ZoomAdapterProtocol(Protocol):
    """Provider API used by T010/T011 without coupling business services."""

    def authorization_url(self, *, state: str, redirect_uri: str) -> str: ...

    def exchange_authorization_code(
        self, *, code: SecretStr, redirect_uri: str
    ) -> OAuthTokenGrant: ...

    def get_identity(self, *, access_token: SecretStr) -> ZoomIdentity: ...

    def get_zak(self, *, access_token: SecretStr) -> ZoomZak: ...

    def sign_host_meeting_sdk(
        self,
        *,
        meeting_number: str,
        zak: SecretStr,
        expires_at: datetime,
    ) -> ZoomSDKSignature: ...

    def sign_participant_meeting_sdk(
        self, *, meeting_number: str, expires_at: datetime
    ) -> ZoomSDKSignature: ...

    def meeting_link(self, *, meeting_number: str, passcode: SecretStr) -> str: ...


__all__ = [
    "OAuthTokenGrant",
    "ZoomAdapterProtocol",
    "ZoomIdentity",
    "ZoomSDKSignature",
    "ZoomZak",
]
