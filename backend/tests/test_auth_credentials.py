from secrets import token_hex

import pytest
from pwdlib.hashers.argon2 import Argon2Hasher

from app.modules.authentication import credentials
from tests.auth_fixtures import secrets_absent

EMAIL = "synthetic@example.com"


@pytest.mark.parametrize(
    "incoming,normalized",
    [
        ("   User@Example.COM  ", "user@example.com"),
        ("FIRST.Last+TAG@example.com", "first.last+tag@example.com"),
        ("ÜSER@Example.COM", "üser@example.com"),
    ],
)
def test_normalize_email(incoming, normalized):
    assert credentials.normalize_email(incoming) == normalized


@pytest.mark.parametrize(
    "bad", [" ", "invalid", "Name <valid@example.com>", "a@@example.com"]
)
def test_invalid_email_redacts_input(bad):
    with pytest.raises(
        credentials.CredentialValidationError, match="^VALIDATION_ERROR$"
    ) as error:
        credentials.normalize_email(bad)
    secrets_absent((bad,), str(error.value))


@pytest.mark.parametrize("size", [7, 8, 128, 129])
def test_password_length_counts_unicode_code_points(size):
    value = ("éX9!弓aTz" * 17)[:size]
    if size in {7, 129}:
        with pytest.raises(
            credentials.CredentialValidationError, match="^VALIDATION_ERROR$"
        ):
            credentials.validate_new_password(value, email=EMAIL)
    else:
        credentials.validate_new_password(value, email=EMAIL)


@pytest.mark.parametrize(
    "weak",
    [
        "  PASSWORD123 ",
        "SYNTHETIC@example.com",
        "Synthetic",
        "Display User",
        "Telemedicine AI",
        "aaaaaaaa",
        "abcdefgh",
        "98765432",
        "poiuytrewq",
        "        ",
    ],
)
def test_password_weak_patterns_and_blocklist(weak):
    with pytest.raises(credentials.CredentialValidationError, match="^PASSWORD_WEAK$"):
        credentials.validate_new_password(
            weak, email=EMAIL, display_name="Display User"
        )


def test_invalid_utf8_input_redacted():
    with pytest.raises(
        credentials.CredentialValidationError, match="^VALIDATION_ERROR$"
    ):
        credentials.validate_new_password("A!example\ud800", email=EMAIL)


@pytest.mark.parametrize("temporary", [False, True])
def test_credentials_store_only_phc_and_preserve_exact_input(temporary):
    password = f" Éa!{token_hex(8)}z  "
    fields = credentials.build_user_credentials(
        " Synthetic@Example.COM ",
        password,
        temporary=temporary,
    )
    assert fields.email == EMAIL
    assert fields.must_change_password is temporary
    assert fields.password_hash.startswith("$argon2id$")
    assert credentials.verify_password(password, fields.password_hash).valid
    assert not credentials.verify_password(password.strip(), fields.password_hash).valid
    assert not credentials.verify_password(
        password.replace("É", "E\u0301"), fields.password_hash
    ).valid
    other_hash = credentials.hash_new_password(password, email=EMAIL)
    if other_hash == fields.password_hash:
        pytest.fail("Salt was reused", pytrace=False)
    secrets_absent((password, fields.password_hash), repr(fields))


def test_missing_account_uses_same_argon2id_cost(monkeypatch):
    value = f"A!{token_hex(12)}z"
    valid_hash = credentials.hash_new_password(value, email=EMAIL)
    calls = []
    real_verify = credentials._PASSWORD_HASH.verify

    def observe(candidate, encoded):
        calls.append(encoded.split("$")[:4])
        return real_verify(candidate, encoded)

    monkeypatch.setattr(credentials._PASSWORD_HASH, "verify", observe)
    assert not credentials.verify_password(value, None).valid
    assert not credentials.verify_password(value, "synthetic-corrupt-hash").valid
    assert not credentials.verify_password(value + "x", valid_hash).valid
    assert len(calls) == 3 and calls[0] == calls[1] == calls[2]


def test_successful_verification_suggests_rehash_for_older_parameters():
    password = f"A!{token_hex(12)}z"
    old = Argon2Hasher(time_cost=1, memory_cost=1024, parallelism=1).hash(password)
    verified = credentials.verify_password(password, old)
    assert verified.valid and verified.replacement_hash is not None
    assert (
        credentials.verify_password(
            password, verified.replacement_hash
        ).replacement_hash
        is None
    )
    secrets_absent((password, old, verified.replacement_hash), repr(verified))
