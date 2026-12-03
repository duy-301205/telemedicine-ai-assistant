from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest

from app.modules.authentication.access_tokens import (
    AccessIdentity,
    AccessTokenError,
    issue_access_token,
    verify_access_token,
)
from tests.auth_fixtures import secrets_absent

pytest_plugins = ("tests.auth_fixtures",)
NOW = datetime(2026, 1, 1, 0, 0, 0, 123456, tzinfo=UTC)


@pytest.mark.parametrize("lifetime", [3600, 5, 0.25])
def test_access_token_lifecycle(auth_config, lifetime):
    user, session = uuid4(), uuid4()
    absolute = NOW + timedelta(seconds=lifetime)
    issued = issue_access_token(
        auth_config,
        user_id=user,
        session_id=session,
        now=NOW,
        absolute_expires_at=absolute,
    )
    deadline = min(absolute, NOW + timedelta(minutes=15))
    assert issued.expires_in == {3600: 900, 5: 5, 0.25: 1}[lifetime]
    assert verify_access_token(
        auth_config, issued.access_token, now=deadline - timedelta(milliseconds=1)
    ) == AccessIdentity(user, session)
    with pytest.raises(AccessTokenError):
        verify_access_token(auth_config, issued.access_token, now=deadline)
    secrets_absent((issued.access_token,), repr(issued))


@pytest.mark.parametrize(
    "case",
    [
        "signature",
        "algorithm",
        "type",
        "issuer",
        "audience",
        "audience-array",
        "bad-sub",
        "bad-sid",
        "future",
        "not-before",
        "expired",
        "overlong",
        "boolean-time",
        "string-time",
        "nonfinite-time",
        "critical",
        "missing-iss",
        "missing-aud",
        "missing-sub",
        "missing-sid",
        "missing-iat",
        "missing-exp",
    ],
)
def test_invalid_access_tokens_are_rejected_without_echo(auth_config, case):
    now = NOW.timestamp()
    claims = dict(
        iss=auth_config.jwt_issuer,
        aud=auth_config.jwt_audience,
        sub=str(uuid4()),
        sid=str(uuid4()),
        iat=now,
        exp=now + 60,
    )
    changes = {
        "issuer": {"iss": "wrong"},
        "audience": {"aud": "wrong"},
        "audience-array": {"aud": [auth_config.jwt_audience]},
        "bad-sub": {"sub": "invalid"},
        "bad-sid": {"sid": "invalid"},
        "future": {"iat": now + 1},
        "not-before": {"nbf": now + 1},
        "expired": {"exp": now},
        "overlong": {"exp": now + 901},
        "boolean-time": {"iat": True},
        "string-time": {"exp": str(now + 60)},
        "nonfinite-time": {"exp": float("inf")},
    }
    claims.update(changes.get(case, {}))
    if case.startswith("missing-"):
        del claims[case.removeprefix("missing-")]
    headers = {"typ": "JWT" if case == "type" else "at+jwt"}
    if case == "critical":
        headers.update(crit=["synthetic"], synthetic=True)
    token = jwt.encode(
        claims,
        auth_config.rate_hmac_key if case == "signature" else auth_config.jwt_key,
        algorithm="HS512" if case == "algorithm" else "HS256",
        headers=headers,
    )
    with pytest.raises(
        AccessTokenError, match="^Access token is unavailable$"
    ) as error:
        verify_access_token(auth_config, token, now=NOW)
    secrets_absent(
        (token, auth_config.jwt_key.hex()), str(error.value), repr(auth_config)
    )


def test_access_identity_contains_no_authorization_claims(auth_config):
    user, session = uuid4(), uuid4()
    token = jwt.encode(
        dict(
            iss=auth_config.jwt_issuer,
            aud=auth_config.jwt_audience,
            sub=str(user),
            sid=str(session),
            iat=NOW.timestamp(),
            exp=NOW.timestamp() + 60,
            role="ADMIN",
        ),
        auth_config.jwt_key,
        algorithm="HS256",
        headers={"typ": "at+jwt"},
    )
    identity = verify_access_token(auth_config, token, now=NOW)
    assert identity == AccessIdentity(user, session)
    assert not hasattr(identity, "role")


def test_cannot_issue_after_deadline(auth_config):
    with pytest.raises(AccessTokenError):
        issue_access_token(
            auth_config,
            user_id=uuid4(),
            session_id=uuid4(),
            now=NOW,
            absolute_expires_at=NOW,
        )
