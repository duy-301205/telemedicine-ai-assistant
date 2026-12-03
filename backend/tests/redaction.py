import os
import re
from urllib.parse import parse_qsl, urlsplit

_SENSITIVE_ENV_VARS = ("TEST_DATABASE_URL", "DATABASE_URL", "FOUNDATION_CANARY")
_DB_URL_PATTERN = re.compile(
    r"postgresql(?:\+[a-z0-9_]+)?://[^\s'\",;)}\]]+",
    re.IGNORECASE,
)


class RedactedStr(str):
    """String subclass whose repr hides sensitive values in tracebacks and locals."""

    def __repr__(self) -> str:
        return "'<REDACTED>'"


def _redact_db_url_match(match: re.Match[str]) -> str:
    raw = match.group(0)
    try:
        parts = urlsplit(raw)
    except ValueError:
        return "<REDACTED_DATABASE_URL>"
    if not parts.scheme or not parts.netloc:
        return "<REDACTED_DATABASE_URL>"
    host_part = parts.netloc.rsplit("@", 1)[-1]
    netloc = f"***:***@{host_part}" if "@" in parts.netloc else host_part
    query = "?<REDACTED_QUERY>" if parts.query else ""
    return f"{parts.scheme}://{netloc}{parts.path}{query}"


def _extract_url_secrets(raw_url: str) -> list[str]:
    extracted: list[str] = []
    try:
        parts = urlsplit(raw_url)
    except ValueError:
        return extracted
    if parts.password:
        extracted.append(parts.password)
    if parts.query:
        for _key, value in parse_qsl(parts.query, keep_blank_values=False):
            if value:
                extracted.append(value)
    return extracted


def collect_sensitive_values(*extra: str) -> tuple[str, ...]:
    values: list[str] = []
    for name in _SENSITIVE_ENV_VARS:
        val = os.environ.get(name)
        if val:
            values.append(val)
            if "://" in val:
                values.extend(_extract_url_secrets(val))
    for item in extra:
        if item:
            values.append(item)
    return tuple(sorted(set(values), key=len, reverse=True))


def sanitize_sensitive_text(text: str, *extra: str) -> str:
    if not text:
        return text
    sanitized = text
    for secret in collect_sensitive_values(*extra):
        if secret in sanitized:
            sanitized = sanitized.replace(secret, "<REDACTED>")
    return _DB_URL_PATTERN.sub(_redact_db_url_match, sanitized)
