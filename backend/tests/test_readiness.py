from pathlib import Path
from uuid import uuid4

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

from app.core.config import DatabaseConfigurationError
from app.main import create_app

pytestmark = pytest.mark.foundation

PATH = "/api/health/ready"
UNAVAILABLE = {"status": "not_ready", "code": "DATABASE_UNAVAILABLE"}
READY = {"status": "ready"}
CANARY = "fake-query-canary"


def assert_response(response, status, payload):
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-type"] == "application/json"
    assert response.json() == payload


def test_generated_openapi_matches_contract():
    contract = (
        Path(__file__).resolve().parents[2]
        / "specs/001-foundation/contracts/readiness.openapi.yaml"
    )
    assert create_app().openapi() == yaml.safe_load(
        contract.read_text(encoding="utf-8")
    )


def test_ready_with_real_postgresql(test_database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", test_database_url)
    with TestClient(create_app()) as client:
        assert_response(client.get(PATH), 200, READY)
        head = client.head(PATH)
        assert head.status_code == 200
        assert head.headers["cache-control"] == "no-store"
        assert head.content == b""


def test_startup_rejects_missing_database_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(DatabaseConfigurationError, match="^DATABASE_URL$"):
        with TestClient(create_app()):
            pytest.fail("Startup should reject a missing DATABASE_URL")


def test_unavailable_with_real_connection_failure(
    test_database_url, monkeypatch, caplog
):
    url = make_url(test_database_url).set(database=f"missing_{uuid4().hex}")
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    with TestClient(create_app()) as client:
        response = client.get(PATH)
        head = client.head(PATH)
    assert_response(response, 503, UNAVAILABLE)
    assert head.status_code == 503
    assert head.headers["cache-control"] == "no-store"
    assert head.content == b""
    assert url.database not in response.text + caplog.text


def test_query_failure_double_after_real_connection(
    test_database_url, monkeypatch, caplog
):
    monkeypatch.setenv("DATABASE_URL", test_database_url)
    app = create_app()
    with TestClient(app) as client:
        engine = app.state.database_engine

        def fail_query(conn, cursor, statement, parameters, context, executemany):
            assert not conn.closed
            assert statement == "SELECT 1"
            raise OperationalError(statement, parameters, RuntimeError(CANARY))

        event.listen(engine, "before_cursor_execute", fail_query)
        try:
            response = client.get(PATH)
            assert_response(response, 503, UNAVAILABLE)
            head = client.head(PATH)
            assert head.status_code == 503
            assert head.headers["cache-control"] == "no-store"
            assert head.content == b""
            assert CANARY not in response.text + caplog.text
        finally:
            event.remove(engine, "before_cursor_execute", fail_query)
        assert_response(client.get(PATH), 200, READY)
        head_ok = client.head(PATH)
        assert head_ok.status_code == 200
        assert head_ok.content == b""
