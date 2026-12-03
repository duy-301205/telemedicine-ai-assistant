import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv6Address, ip_address
from urllib.parse import urlsplit


class AuthConfigurationError(RuntimeError):
    """An authentication setting is missing or invalid."""


MAX_LOGIN_SLOTS = 8
MAX_VERIFIER_SLOTS = 4


@dataclass(frozen=True, slots=True)
class AuthConfig:
    jwt_key: bytes = field(repr=False)
    rate_hmac_key: bytes = field(repr=False)
    jwt_issuer: str
    jwt_audience: str
    origin: str
    trusted_proxy_ips: frozenset[IPv4Address | IPv6Address]
    cookie_secure: bool
    login_body_bytes: int
    login_slots: int
    verifier_slots: int
    workers: int
    body_timeout_ms: int
    lock_timeout_ms: int

    @property
    def login_slots_per_worker(self) -> int:
        return self.login_slots // self.workers

    @property
    def verifier_slots_per_worker(self) -> int:
        return self.verifier_slots // self.workers


def _required(env: Mapping[str, str], name: str) -> str:
    value = env.get(name)
    if not value:
        raise AuthConfigurationError(f"{name}: missing")
    return value


def _key(env: Mapping[str, str], name: str) -> bytes:
    value = _required(env, name)
    if re.fullmatch(r"(?:[0-9A-Fa-f]{2}){32,}", value) is None:
        raise AuthConfigurationError(f"{name}: invalid hex key")
    return bytes.fromhex(value)


def _integer(env: Mapping[str, str], name: str, default: int, maximum: int) -> int:
    raw = env.get(name, str(default))
    if re.fullmatch(r"[0-9]{1,10}", raw):
        value = int(raw)
        if 1 <= value <= maximum:
            return value
    raise AuthConfigurationError(f"{name}: invalid positive integer")


def _identifier(env: Mapping[str, str], name: str) -> str:
    value = _required(env, name)
    if re.fullmatch(r"[!-~]+", value) is None:
        raise AuthConfigurationError(f"{name}: invalid identifier")
    return value


def _canonical_host(host: str) -> bool:
    try:
        return str(ip_address(host)) == host
    except ValueError:
        labels = host.split(".")
        return (
            len(host) <= 253
            and not labels[-1].isdigit()
            and all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                for label in labels
            )
        )


def _origin(env: Mapping[str, str]) -> tuple[str, bool]:
    name = "AUTH_ORIGIN"
    origin = _required(env, name)
    allow_http = env.get("AUTH_ALLOW_HTTP_LOOPBACK", "0")
    if allow_http not in {"0", "1"}:
        raise AuthConfigurationError("AUTH_ALLOW_HTTP_LOOPBACK: invalid flag")
    if re.fullmatch(r"https?://[a-z0-9.\[\]:-]+", origin):
        try:
            parts = urlsplit(origin)
            port = parts.port
        except ValueError:
            pass
        else:
            host = parts.hostname
            if host and _canonical_host(host) and (port is None or port > 0):
                authority = f"[{host}]" if ":" in host else host
                default_port = 443 if parts.scheme == "https" else 80
                if port is not None and port != default_port:
                    authority += f":{port}"
                if origin == f"{parts.scheme}://{authority}":
                    if parts.scheme == "https":
                        return origin, True
                    if allow_http == "1" and host in {"127.0.0.1", "::1", "localhost"}:
                        return origin, False
    raise AuthConfigurationError(f"{name}: invalid origin")


def _proxy_ips(env: Mapping[str, str]) -> frozenset[IPv4Address | IPv6Address]:
    raw = env.get("AUTH_TRUSTED_PROXY_IPS", "")
    if not raw:
        return frozenset()
    try:
        addresses = frozenset(ip_address(value.strip()) for value in raw.split(","))
    except ValueError:
        raise AuthConfigurationError(
            "AUTH_TRUSTED_PROXY_IPS: invalid address"
        ) from None
    if any(
        address.is_unspecified or address.is_multicast or "%" in str(address)
        for address in addresses
    ):
        raise AuthConfigurationError("AUTH_TRUSTED_PROXY_IPS: invalid address")
    return addresses


def load_auth_config(env: Mapping[str, str] | None = None) -> AuthConfig:
    env = os.environ if env is None else env
    jwt_key = _key(env, "AUTH_JWT_KEY_HEX")
    rate_key = _key(env, "AUTH_RATE_HMAC_KEY_HEX")
    if jwt_key == rate_key:
        raise AuthConfigurationError("AUTH_RATE_HMAC_KEY_HEX: duplicate key")

    origin, cookie_secure = _origin(env)
    login_slots = _integer(env, "AUTH_LOGIN_SLOTS", MAX_LOGIN_SLOTS, MAX_LOGIN_SLOTS)
    verifier_slots = _integer(
        env, "AUTH_VERIFIER_SLOTS", MAX_VERIFIER_SLOTS, MAX_VERIFIER_SLOTS
    )
    workers = _integer(env, "AUTH_WORKERS", 1, 1)
    return AuthConfig(
        jwt_key=jwt_key,
        rate_hmac_key=rate_key,
        jwt_issuer=_identifier(env, "AUTH_JWT_ISSUER"),
        jwt_audience=_identifier(env, "AUTH_JWT_AUDIENCE"),
        origin=origin,
        trusted_proxy_ips=_proxy_ips(env),
        cookie_secure=cookie_secure,
        login_body_bytes=_integer(env, "AUTH_LOGIN_BODY_BYTES", 16_384, 2**31 - 1),
        login_slots=login_slots,
        verifier_slots=verifier_slots,
        workers=workers,
        body_timeout_ms=_integer(env, "AUTH_BODY_TIMEOUT_MS", 5_000, 2**31 - 1),
        lock_timeout_ms=_integer(env, "AUTH_LOCK_TIMEOUT_MS", 1_000, 2**31 - 1),
    )
