from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import token_hex
from threading import Barrier, Event, get_ident
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from alembic.util import CommandError
from fastapi.testclient import TestClient
from pwdlib import PasswordHash
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema, DropSchema

from app.core.auth_config import load_auth_config
from app.db.probe import create_database_engine
from app.main import create_app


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
                # Schema cleanup on emulated PostgreSQL can exceed the app timeout.
                connection.execute(text("SET LOCAL statement_timeout = '30s'"))
                connection.execute(DropSchema(schema, cascade=True))
    finally:
        admin_engine.dispose()


class AuthHTTP:
    def __init__(self, app, origin):
        self.app = app
        self.origin = origin

    def request(
        self,
        method,
        path,
        *,
        access=None,
        refresh=None,
        headers=None,
        peer="192.0.2.1",
        **kwargs,
    ):
        request_headers = {"Origin": self.origin, "X-CSRF-Protection": "1"}
        if access is not None:
            request_headers["Authorization"] = f"Bearer {access}"
        if refresh is not None:
            request_headers["Cookie"] = f"refresh_token={refresh}"
        request_headers.update(headers or {})
        client = TestClient(
            self.app,
            base_url=self.origin,
            client=(peer, 50000),
            raise_server_exceptions=False,
        )
        try:
            return client.request(method, path, headers=request_headers, **kwargs)
        finally:
            client.close()

    def login(self, email, password, **kwargs):
        return self.request(
            "POST",
            "/api/auth/login",
            json={"email": email, "password": password},
            **kwargs,
        )


def expect(response, status, code=None):
    assert response.status_code == status
    assert response.headers.get("Cache-Control") == "no-store"
    if code is not None:
        data = response.json()
        assert set(data) == {"code", "message"}
        if data["code"] != code or not isinstance(data["message"], str):
            pytest.fail("Unexpected contract error payload", pytrace=False)
    return response


def secrets_absent(markers, *outputs):
    if any(marker and marker in output for marker in markers for output in outputs):
        pytest.fail(
            "Synthetic credential or sensitive marker was exposed", pytrace=False
        )


def credentials(response):
    token = response.json()
    if not token.get("access_token") or not response.cookies.get("refresh_token"):
        pytest.fail("Missing session credentials", pytrace=False)
    return token["access_token"], response.cookies["refresh_token"], token["session_id"]


def simultaneous(*calls):
    start = Barrier(len(calls), timeout=10)

    def invoke(call):
        start.wait()
        return call()

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        futures = [pool.submit(invoke, call) for call in calls]
        return [future.result(timeout=20) for future in futures]


def actor_commit_order(engine, actor, mutation, *, actor_first, revoke_sql):
    """Hold one transaction at its write boundary and run its competitor independently."""
    boundary = Event()
    release = Event()
    caller = get_ident()

    def pause(_conn, _cursor, statement, _params, _context, _many):
        sql = " ".join(statement.lower().replace('"', "").split())
        if get_ident() == caller:
            return
        if actor_first and "for update" in sql and "users" in sql:
            boundary.set()
        if not actor_first and sql.startswith(("update users", "insert into users")):
            boundary.set()
            if not release.wait(3):
                raise RuntimeError("Mutation synchronization timed out")

    def revoke(connection):
        connection.execute(text(revoke_sql), {"actor": actor})

    event.listen(engine, "before_cursor_execute", pause)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            if actor_first:
                with engine.begin() as connection:
                    revoke(connection)
                    pending = pool.submit(mutation)
                    assert boundary.wait(3), "Mutation did not reach the actor lock"
                return pending.result(timeout=10)

            def competing_revocation():
                with engine.begin() as connection:
                    revoke(connection)

            pending = pool.submit(mutation)
            try:
                assert boundary.wait(3), "Mutation did not reach its write boundary"
                competitor = pool.submit(competing_revocation)
            finally:
                release.set()
            response = pending.result(timeout=10)
            competitor.result(timeout=10)
            return response
    finally:
        event.remove(engine, "before_cursor_execute", pause)


@pytest.fixture
def auth_app(auth_config, auth_clock):
    app = create_app()
    # Integration seams for the upcoming auth wiring, also set by auth_http.
    app.state.auth_config = auth_config
    app.state.auth_clock = auth_clock
    return app


@pytest.fixture
def auth_http_unseeded(auth_app, auth_config):
    # No startup side effects are needed for requests to an unwired route.
    return AuthHTTP(auth_app, auth_config.origin)


@pytest.fixture
def auth_schema(auth_db_engine):
    cfg = Config()
    cfg.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[1] / "migrations")
    )
    scripts = ScriptDirectory.from_config(cfg)
    try:
        revisions = list(
            scripts.walk_revisions(base="base", head="0002_auth_user_management")
        )
    except CommandError:
        pytest.fail(
            "Auth integration prerequisite missing: revision 0002_auth_user_management",
            pytrace=False,
        )
    with auth_db_engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            for revision in reversed(revisions):
                revision.module.upgrade()
    return auth_db_engine


@pytest.fixture
def auth_production_http(auth_config, auth_clock):
    app = create_app(enable_auth=True)
    app.state.auth_config = auth_config
    app.state.auth_clock = auth_clock
    return AuthHTTP(app, auth_config.origin)


@pytest.fixture
def auth_http(auth_production_http, auth_schema):
    auth_production_http.app.state.database_engine = auth_schema
    return auth_production_http


@pytest.fixture
def auth_user(auth_schema, auth_clock):
    hasher = PasswordHash.recommended()

    def create(role="DOCTOR", *, status="ACTIVE", temporary=False):
        user_id = uuid4()
        email = f"user-{user_id.hex}@example.com"
        password = f"A!{token_hex(12)}z"
        with auth_schema.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO users (id, email, display_name, password_hash, role, status, "
                    "must_change_password, created_at, updated_at) "
                    "VALUES (:id, :email, 'Synthetic user', :hash, :role, :status, :temporary, :now, :now)"
                ),
                dict(
                    id=user_id,
                    email=email,
                    hash=hasher.hash(password),
                    role=role,
                    status=status,
                    temporary=temporary,
                    now=auth_clock(),
                ),
            )
        return user_id, email, password

    return create
