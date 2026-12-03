from datetime import UTC, datetime, timedelta
from secrets import token_hex
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema, DropSchema

from app.core.auth_config import load_auth_config
from app.db.probe import create_database_engine


class AuthTestClock:
    def __init__(self) -> None:
        self._now = datetime(2026, 1, 1, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        self._now += delta


@pytest.fixture
def auth_clock():
    return AuthTestClock()


@pytest.fixture
def auth_env():
    return {
        "AUTH_JWT_KEY_HEX": token_hex(32),
        "AUTH_RATE_HMAC_KEY_HEX": token_hex(32),
        "AUTH_JWT_ISSUER": "test-auth-issuer",
        "AUTH_JWT_AUDIENCE": "test-auth-audience",
        "AUTH_ORIGIN": "http://127.0.0.1:5173",
        "AUTH_ALLOW_HTTP_LOOPBACK": "1",
    }


@pytest.fixture
def auth_config(auth_env):
    return load_auth_config(auth_env)


@pytest.fixture
def auth_db_engine(test_database_url):
    # TEST_DATABASE_URL must designate a disposable PostgreSQL test database.
    url = make_url(test_database_url)
    if url.drivername != "postgresql+psycopg":
        pytest.fail("TEST_DATABASE_URL: invalid test database driver", pytrace=False)

    schema = f"auth_test_{uuid4().hex}"
    admin_engine = create_database_engine(url)
    engine = create_engine(
        url,
        poolclass=NullPool,
        connect_args={
            "connect_timeout": 2,
            "options": f"-c search_path={schema} -c statement_timeout=5000",
        },
        hide_parameters=True,
    )
    try:
        with admin_engine.begin() as connection:
            connection.execute(CreateSchema(schema))
        try:
            yield engine
        finally:
            engine.dispose()
            with admin_engine.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
    finally:
        admin_engine.dispose()
