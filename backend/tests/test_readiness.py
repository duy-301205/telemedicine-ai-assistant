from uuid import uuid4

import pytest
from app.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

from app.core.config import DatabaseConfigurationError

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
    operation = create_app().openapi()["paths"][PATH]["get"]
    assert operation["operationId"] == "checkReadiness"
    responses = operation["responses"]
    assert set(responses) == {"200", "503"}
    for status, body in (("200", READY), ("503", UNAVAILABLE)):
        response = responses[status]
        assert response["headers"]["Cache-Control"] == {
            "required": True,
            "schema": {"type": "string", "const": "no-store"},
        }
        media = response["content"]["application/json"]
        assert media["example"] == body
        schema = media["schema"]
        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == set(body)
        assert schema["properties"] == {
            key: {"const": val} for key, val in body.items()
        }


def test_ready_with_real_postgresql(test_database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", test_database_url)
    with TestClient(create_app()) as client:
        assert_response(client.get(PATH), 200, READY)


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
    assert_response(response, 503, UNAVAILABLE)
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
            assert CANARY not in response.text + caplog.text
        finally:
            event.remove(engine, "before_cursor_execute", fail_query)
        assert_response(client.get(PATH), 200, READY)
