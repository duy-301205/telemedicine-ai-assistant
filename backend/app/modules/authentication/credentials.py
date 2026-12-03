from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from secrets import token_hex

from pwdlib import PasswordHash
from pwdlib.exceptions import (
    HashGenerationError,
    HashVerificationError,
    UnknownHashError,
)
from pwdlib.hashers.argon2 import Argon2Hasher
from pydantic import EmailStr, TypeAdapter, ValidationError

_EMAIL = TypeAdapter(EmailStr)
_PASSWORD_HASH = PasswordHash((Argon2Hasher(),))
_BLOCKLIST_SHA256 = "6941a5316b2c3576248df5d229f233cce166fe7e9629b7c7c578ddadd213a095"
_ORDERED_ROWS = (
    "abcdefghijklmnopqrstuvwxyz",
    "0123456789",
    "1234567890",
    "1234567890-=",
    "qwertyuiop[]",
    "asdfghjkl;'",
    "zxcvbnm,./",
)
_SERVICE_WORDS = {"telemedicine", "telemedicine ai", "telemedicine_ai"}


class CredentialValidationError(ValueError):
    """Credential input failed validation without echoing the input."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class CredentialServiceError(RuntimeError):
    """The password hashing service could not complete its operation."""


def _load_blocklist() -> frozenset[str]:
    # Project-authored generic examples, version 1. No imported account data.
    # The checksum is over UTF-8 with LF, independent of checkout line endings.
    contents = (
        Path(__file__).with_name("weak_passwords_v1.txt").read_text(encoding="utf-8")
    )
    if sha256(contents.encode("utf-8")).hexdigest() != _BLOCKLIST_SHA256:
        raise CredentialServiceError("Password blocklist integrity check failed")
    return frozenset(line.casefold() for line in contents.splitlines())


_BLOCKLIST = _load_blocklist()
_DUMMY_HASH = _PASSWORD_HASH.hash(token_hex(32))


@dataclass(frozen=True, slots=True)
class PasswordVerification:
    valid: bool
    replacement_hash: str | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class UserCredentials:
    email: str
    password_hash: str = field(repr=False)
    must_change_password: bool


def normalize_email(value: str) -> str:
    address = value.strip().lower()
    if not address or "<" in address or ">" in address:
        raise CredentialValidationError("VALIDATION_ERROR")
    try:
        return _EMAIL.validate_python(address).lower()
    except ValidationError:
        raise CredentialValidationError("VALIDATION_ERROR") from None


def _utf8_password(password: str) -> bool:
    try:
        password.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def validate_new_password(password: str, *, email: str, display_name: str = "") -> None:
    if not 8 <= len(password) <= 128 or not _utf8_password(password):
        raise CredentialValidationError("VALIDATION_ERROR")

    comparable = password.strip().casefold()
    identity_words = {
        email.casefold(),
        email.split("@", 1)[0].casefold(),
        display_name.strip().casefold(),
    }
    easily_guessed = (
        len(set(comparable)) <= 1
        or comparable in _BLOCKLIST
        or comparable in identity_words
        or comparable in _SERVICE_WORDS
        or any(comparable in row or comparable in row[::-1] for row in _ORDERED_ROWS)
    )
    if easily_guessed:
        raise CredentialValidationError("PASSWORD_WEAK")


def hash_new_password(password: str, *, email: str, display_name: str = "") -> str:
    validate_new_password(password, email=email, display_name=display_name)
    try:
        return _PASSWORD_HASH.hash(password)
    except HashGenerationError:
        raise CredentialServiceError("Password hashing failed") from None


def build_user_credentials(
    email: str,
    password: str,
    *,
    temporary: bool,
    display_name: str = "",
) -> UserCredentials:
    normalized = normalize_email(email)
    return UserCredentials(
        email=normalized,
        password_hash=hash_new_password(
            password, email=normalized, display_name=display_name
        ),
        must_change_password=temporary,
    )


def verify_password(password: str, stored_hash: str | None) -> PasswordVerification:
    """Use a normal-cost dummy verification when the account cannot authenticate."""
    valid_input = 0 < len(password) <= 128 and _utf8_password(password)
    if not valid_input or not stored_hash or not stored_hash.startswith("$argon2id$"):
        _PASSWORD_HASH.verify(password if valid_input else "", _DUMMY_HASH)
        return PasswordVerification(False)

    try:
        valid = _PASSWORD_HASH.verify(password, stored_hash)
    except (HashVerificationError, UnknownHashError):
        _PASSWORD_HASH.verify(password, _DUMMY_HASH)
        return PasswordVerification(False)

    if not valid or not _PASSWORD_HASH.current_hasher.check_needs_rehash(stored_hash):
        return PasswordVerification(valid)
    try:
        return PasswordVerification(True, _PASSWORD_HASH.hash(password))
    except HashGenerationError:
        raise CredentialServiceError("Password hashing failed") from None
