from dataclasses import dataclass, field
from datetime import datetime
from math import ceil, isfinite
from uuid import UUID

import jwt

from app.core.auth_config import AuthConfig

_ALGORITHM = "HS256"
_HEADER_TYPE = "at+jwt"
_MAX_SECONDS = 900
_REQUIRED = ("iss", "aud", "sub", "sid", "iat", "exp")


class AccessTokenError(ValueError):
    def __init__(self) -> None:
        super().__init__("Access token is unavailable")


@dataclass(frozen=True, slots=True)
class IssuedAccessToken:
    access_token: str = field(repr=False)
    expires_in: int


@dataclass(frozen=True, slots=True)
class AccessIdentity:
    user_id: UUID
    session_id: UUID


def _timestamp(value: datetime) -> float:
    if value.utcoffset() is None:
        raise AccessTokenError()
    return value.timestamp()


def issue_access_token(
    config: AuthConfig,
    *,
    user_id: UUID,
    session_id: UUID,
    now: datetime,
    absolute_expires_at: datetime,
) -> IssuedAccessToken:
    issued = _timestamp(now)
    expires = min(issued + _MAX_SECONDS, _timestamp(absolute_expires_at))
    if expires <= issued:
        raise AccessTokenError()
    token = jwt.encode(
        {
            "iss": config.jwt_issuer,
            "aud": config.jwt_audience,
            "sub": str(user_id),
            "sid": str(session_id),
            "iat": issued,
            "exp": expires,
        },
        config.jwt_key,
        algorithm=_ALGORITHM,
        headers={"typ": _HEADER_TYPE},
    )
    return IssuedAccessToken(token, ceil(expires - issued))


def _numeric_date(value: object) -> bool:
    return type(value) in (int, float) and isfinite(value)


def verify_access_token(
    config: AuthConfig, token: str, *, now: datetime
) -> AccessIdentity:
    current = _timestamp(now)
    try:
        decoded = jwt.decode_complete(
            token,
            config.jwt_key,
            algorithms=[_ALGORITHM],
            audience=config.jwt_audience,
            issuer=config.jwt_issuer,
            options={
                "require": list(_REQUIRED),
                "strict_aud": True,
                "verify_exp": False,
                "verify_iat": False,
                "verify_nbf": False,
            },
        )
        header, claims = decoded["header"], decoded["payload"]
        if header.get("typ") != _HEADER_TYPE or "crit" in header:
            raise AccessTokenError()
        issued, expires = claims["iat"], claims["exp"]
        not_before = claims.get("nbf", issued)
        if not all(_numeric_date(value) for value in (issued, expires, not_before)):
            raise AccessTokenError()
        if not (
            issued <= current < expires <= issued + _MAX_SECONDS
            and not_before <= current
        ):
            raise AccessTokenError()
        user_id, session_id = UUID(claims["sub"]), UUID(claims["sid"])
    except (
        jwt.InvalidTokenError,
        ValueError,
        TypeError,
        AttributeError,
        OverflowError,
    ):
        raise AccessTokenError() from None
    return AccessIdentity(user_id, session_id)
