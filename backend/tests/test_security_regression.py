import os
import subprocess
import sys
import tempfile
from pathlib import Path
from secrets import token_hex
from types import SimpleNamespace
from uuid import uuid4

import pytest
from _pytest.outcomes import Failed
from sqlalchemy.engine import make_url

from tests.redaction import RedactedStr, sanitize_sensitive_text
from tests.test_database import assert_clean_cli_failure

_BACKEND = Path(__file__).resolve().parents[1]
_WORKFLOW = _BACKEND.parent / ".github" / "workflows" / "foundation.yml"
_TESTS = Path(__file__).resolve().parent


def _probe_database_url(password: str, token: str) -> str:
    return str(
        make_url("postgresql+psycopg://probe:synthetic@127.0.0.1/probe")
        .set(password=password)
        .update_query_dict({"application_name": token})
    )


def _run_pytest_probe(source: str, *, canary: str, database_url: str):
    with tempfile.TemporaryDirectory(prefix="security_probe_", dir=_TESTS) as directory:
        path = Path(directory) / "test_probe.py"
        path.write_text(source, encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-p",
                "no:cacheprovider",
                "-q",
                "--tb=long",
                str(path),
            ],
            cwd=_BACKEND,
            env={
                **os.environ,
                "FOUNDATION_CANARY": canary,
                "DATABASE_URL": database_url,
                "TEST_DATABASE_URL": database_url,
            },
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    return result


def _assert_failed_without_secrets(result, secrets, *, returncode):
    output = result.stdout + result.stderr
    assert result.returncode == returncode
    assert any(marker in output.lower() for marker in ("traceback", "error", "failed"))
    assert all(secret not in output for secret in secrets)


@pytest.mark.parametrize(
    ("source", "returncode"),
    [
        (
            """import os\nimport pytest\n\n@pytest.fixture\ndef broken_fixture():\n    raise RuntimeError(os.environ['FOUNDATION_CANARY'] + ' ' + os.environ['DATABASE_URL'])\n\ndef test_probe(broken_fixture):\n    pass\n""",
            1,
        ),
        (
            """import os\nimport pytest\n\n@pytest.fixture\ndef broken_fixture():\n    return True\n\ndef test_probe(broken_fixture):\n    pytest.fail(os.environ['FOUNDATION_CANARY'] + ' ' + os.environ['DATABASE_URL'])\n""",
            1,
        ),
    ],
    ids=["fixture-setup", "test-execution"],
)
def test_pytest_failure_paths_keep_exit_status_and_redact_secrets(source, returncode):
    canary = f"fixture-canary-{uuid4().hex}"
    password = f"fixture-password-{token_hex(12)}"
    token = f"fixture-token-{token_hex(12)}"
    database_url = _probe_database_url(password, token)

    result = _run_pytest_probe(source, canary=canary, database_url=database_url)

    _assert_failed_without_secrets(
        result,
        (canary, password, token, database_url),
        returncode=returncode,
    )


@pytest.mark.parametrize("phase,returncode", [("collection", 2), ("execution", 1)])
def test_module_not_found_is_reported_without_canary(phase, returncode):
    canary = f"missing-module-{uuid4().hex}"
    database_url = _probe_database_url(f"password-{token_hex(12)}", "url-token")
    if phase == "collection":
        source = f"import {canary}\n\ndef test_probe():\n    pass\n"
    else:
        source = (
            "import os\n\ndef test_probe():\n"
            "    __import__(os.environ['FOUNDATION_CANARY'])\n"
        )

    result = _run_pytest_probe(source, canary=canary, database_url=database_url)

    _assert_failed_without_secrets(
        result, (canary, database_url), returncode=returncode
    )


@pytest.mark.parametrize(
    "echo_canary", [False, True], ids=["clean-timeout", "canary-timeout"]
)
def test_subprocess_timeout_failure_is_reported_without_output_leak(
    monkeypatch, echo_canary
):
    canary = f"timeout-canary-{uuid4().hex}"
    password = f"timeout-password-{token_hex(12)}"
    token = f"timeout-token-{token_hex(12)}"
    database_url = RedactedStr(_probe_database_url(password, token))
    captured = (
        f"{canary} {database_url} {password} {token}"
        if echo_canary
        else "safe subprocess output"
    )

    def timeout(*_args, **kwargs):
        raise subprocess.TimeoutExpired(
            cmd=kwargs.get("args", "synthetic-child"),
            timeout=0.01,
            output=captured,
            stderr="synthetic stderr",
        )

    monkeypatch.setattr(
        "tests.test_database.subprocess",
        SimpleNamespace(run=timeout, TimeoutExpired=subprocess.TimeoutExpired),
    )
    with pytest.raises(Failed) as failure:
        assert_clean_cli_failure(
            ["synthetic-child"],
            database_url,
            (canary, password, token),
            "sanitized failure",
            None,
        )

    message = str(failure.value)
    expected = "Sensitive configuration appeared" if echo_canary else "timed out"
    assert expected in message
    assert all(
        secret not in message for secret in (canary, password, token, database_url)
    )


def test_canary_gate_rejects_marker_and_accepts_clean_output():
    workflow = _WORKFLOW.read_text(encoding="utf-8")
    assert 'grep -Fq -- "$FOUNDATION_CANARY" "$log"' in workflow

    marker = f"workflow-canary-{uuid4().hex}"

    def gate(output):
        return marker not in output

    assert gate("pytest passed with sanitized output")
    assert not gate(f"pytest failure: {marker}")


def test_password_token_and_database_url_redaction_is_reusable():
    password = f"redaction-password-{token_hex(12)}"
    token = f"redaction-token-{token_hex(12)}"
    database_url = _probe_database_url(password, token)
    raw = f"password={password}; bearer={token}; database={database_url}"

    sanitized = sanitize_sensitive_text(raw, password, token, database_url)

    assert all(secret not in sanitized for secret in (password, token, database_url))
    assert "<REDACTED>" in sanitized
