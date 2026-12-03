import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import event
from sqlalchemy.engine import make_url

from app.core.config import DatabaseConfigurationError, load_database_url
from app.db.probe import check_database, create_database_engine
from tests.redaction import RedactedStr

pytestmark = pytest.mark.foundation


@pytest.mark.parametrize(
    "value",
    [
        None,
        "canary-invalid-url",
        "postgresql://user:canary@localhost/db",
        "postgresql+psycopg://user:canary@localhost",
        "postgresql+psycopg://user:canary@localhost:invalid/db",
        "postgresql+psycopg://user:canary@localhost/db?connect_timeout=10",
        "postgresql+psycopg://user:canary@localhost:65536/db",
        "postgresql+psycopg://user:canary@localhost/db?sslmode=invalid",
        "postgresql+psycopg://user:canary@localhost/db?sslmode=prefer&sslmode=require",
        "postgresql+psycopg://user:canary@localhost/db?token=canary",
    ],
)
def test_invalid_configuration(value, monkeypatch, caplog):
    if value is None:
        monkeypatch.delenv("DATABASE_URL", raising=False)
    else:
        monkeypatch.setenv("DATABASE_URL", value)
    with pytest.raises(DatabaseConfigurationError) as error:
        load_database_url()
    assert str(error.value) == "DATABASE_URL"
    assert error.value.__context__ is None
    assert "canary" not in caplog.text


def test_supported_connection_options(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://user@localhost/db?sslmode=require&application_name=probe",
    )
    assert dict(load_database_url().query) == {
        "sslmode": "require",
        "application_name": "probe",
    }


def assert_clean_cli_failure(command, url, markers, message, exit_code):
    safe_url = RedactedStr(url)
    safe_markers = tuple(RedactedStr(marker) for marker in markers)
    del url, markers
    try:
        result = subprocess.run(
            [sys.executable, "-m", *command],
            cwd=Path(__file__).resolve().parents[1],
            env={**os.environ, "DATABASE_URL": safe_url},
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = (
            exc.stdout.decode("utf-8", errors="replace")
            if isinstance(exc.stdout, bytes)
            else (exc.stdout or "")
        )
        stderr = (
            exc.stderr.decode("utf-8", errors="replace")
            if isinstance(exc.stderr, bytes)
            else (exc.stderr or "")
        )
        timed_out_output = stdout + stderr
        if any(marker in timed_out_output for marker in (safe_url, *safe_markers)):
            pytest.fail(
                "Sensitive configuration appeared in timed-out CLI output",
                pytrace=False,
            )
        pytest.fail(
            f"CLI command timed out after {exc.timeout}s: {' '.join(command)}",
            pytrace=False,
        )
    output = result.stdout + result.stderr
    if any(marker in output for marker in (safe_url, *safe_markers)):
        pytest.fail("Sensitive configuration appeared in CLI output", pytrace=False)
    if result.returncode == 0 or (
        exit_code is not None and result.returncode != exit_code
    ):
        pytest.fail(f"Unexpected CLI exit code: {result.returncode}", pytrace=False)
    if message not in output:
        pytest.fail("Expected sanitized CLI error message", pytrace=False)
    if command[0] == "alembic":
        assert "Traceback" not in output


@pytest.mark.parametrize(
    ("command", "message", "exit_code"),
    [
        (["alembic", "upgrade", "head"], "Invalid DATABASE_URL.", None),
        (
            ["uvicorn", "app.main:app", "--port", "0"],
            "DatabaseConfigurationError: DATABASE_URL",
            3,
        ),
    ],
    ids=["alembic", "uvicorn"],
)
def test_cli_rejects_invalid_configuration_without_leaking(command, message, exit_code):
    password = RedactedStr(f"fake-password-{uuid4().hex}")
    option = RedactedStr(f"fake-token-{uuid4().hex}")
    url = RedactedStr(
        f"postgresql+psycopg://user:{password}@localhost/db?sslmode={option}"
    )
    assert_clean_cli_failure(command, url, (password, option), message, exit_code)


def test_migration_connection_failure_does_not_leak(test_database_url):
    password = RedactedStr(f"fake-password-{uuid4().hex}")
    database = f"fake_database_{uuid4().hex}"
    option = RedactedStr(f"fake-option-{uuid4().hex}")
    url = make_url(test_database_url).set(password=password, database=database)
    url = url.update_query_dict({"application_name": option})
    assert_clean_cli_failure(
        ["alembic", "upgrade", "head"],
        RedactedStr(url.render_as_string(hide_password=False)),
        (password, database, option),
        "Database migration failed.",
        None,
    )


def test_probe_executes_query_on_real_postgresql(test_database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", test_database_url)
    engine = create_database_engine(load_database_url())
    statements = []

    @event.listens_for(engine, "before_cursor_execute")
    def record_query(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    try:
        assert check_database(engine) is True
        assert statements == ["SELECT 1"]
    finally:
        engine.dispose()
