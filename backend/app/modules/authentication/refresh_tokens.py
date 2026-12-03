import re
from dataclasses import dataclass, field
from hashlib import sha256
from secrets import token_urlsafe

_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]")


@dataclass(frozen=True, slots=True)
class RefreshSecret:
    value: str = field(repr=False)
    digest: bytes = field(repr=False)


def new_refresh_secret() -> RefreshSecret:
    value = token_urlsafe(32)
    return RefreshSecret(value, sha256(value.encode("ascii")).digest())


def refresh_digest(value: str | None) -> bytes | None:
    if value is None or _TOKEN_PATTERN.fullmatch(value) is None:
        return None
    return sha256(value.encode("ascii")).digest()
