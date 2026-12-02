import pytest
from sqlalchemy import event

from app.core.config import DatabaseConfigurationError, load_database_url
from app.db.probe import check_database, create_database_engine


@pytest.mark.parametrize(
    "value",
    [
        None,
        "canary-invalid-url",
        "postgresql://user:canary@localhost/db",
        "postgresql+psycopg://user:canary@localhost",
        "postgresql+psycopg://user:canary@localhost:invalid/db",
        "postgresql+psycopg://user:canary@localhost/db?connect_timeout=10",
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
