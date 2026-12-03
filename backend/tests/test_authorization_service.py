from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from time import monotonic, sleep
from typing import Annotated
from uuid import uuid4

import jwt
import pytest
from fastapi import Depends
from sqlalchemy import event, select, text, update
from sqlalchemy.exc import OperationalError
from starlette.responses import Response

from app.db.auth_models import AuditLog, AuthenticationSession, User
from app.modules.audit.service import write_audit
from app.modules.authorization.dependencies import (
    Authorization,
    AuthorizationError,
    Permission,
    RequestAuthorization,
    Role,
    request_authorization,
)
from app.modules.users.admin_guard import lock_admin_guard
from tests import test_authorization as test_first
from tests.auth_fixtures import expect, secrets_absent
from tests.test_session_service import auth_http as session_http  # noqa: F401
from tests.test_session_service import sessions  # noqa: F401

pytest_plugins = ("tests.auth_fixtures",)
test_a3_admin_operation_matrix = test_first.test_a3_admin_operation_matrix
test_a3_1_personal_routes_without_authority = (
    test_first.test_a3_1_personal_routes_without_authority
)

AuthRequest = Annotated[RequestAuthorization, Depends(request_authorization)]


@pytest.fixture
def auth_http(request, auth_schema):
    http = request.getfixturevalue("session_http")
    app = http.app
    app.state.database_engine = auth_schema
    app.router.routes[:] = [
        route for route in app.routes if getattr(route, "path", None) != "/api/auth/me"
    ]

    @app.get("/api/auth/me")
    def me(auth: AuthRequest):
        principal = auth.require(Permission.ACCOUNT)
        auth.record_successful_activity(Permission.ACCOUNT)
        return {"role": principal.role}

    @app.post("/api/auth/change-password", status_code=204)
    def change(auth: AuthRequest):
        with auth.mutation(Permission.CHANGE_PASSWORD):
            return Response(status_code=204)

    # Test-only routes expose each permission check without implementing user management.
    def add_admin_route(method, path, status):
        def admin(auth: AuthRequest):
            if method == "GET":
                auth.require(Permission.ADMIN)
            else:
                with auth.mutation(Permission.ADMIN):
                    pass
            return Response(status_code=status)

        app.add_api_route(path, admin, methods=[method], status_code=status)

    for method, path, _, status in test_first.ADMIN_CASES:
        add_admin_route(method, path, status)
    return http


@pytest.fixture
def authorizer(auth_schema, auth_config, auth_clock):
    return Authorization(auth_schema, auth_config, clock=auth_clock)


@pytest.fixture
def issue(auth_user, auth_schema, request):
    session_service = request.getfixturevalue("sessions")

    def token(role="DOCTOR", *, temporary=False):
        user, _, _ = auth_user(role, temporary=temporary)
        with auth_schema.begin() as conn:
            stored = conn.scalar(select(User.password_hash).where(User.id == user))
            return user, session_service.open_session(
                conn, user_id=user, verified_password_hash=stored
            )

    return token


@pytest.mark.parametrize("role", list(Role))
@pytest.mark.parametrize("temporary", [False, True], ids=["full", "restricted"])
def test_roles_and_restricted_password_change(authorizer, issue, role, temporary):
    _, grant = issue(role, temporary=temporary)
    token = grant.access.access_token
    assert authorizer.require(token, Permission.CHANGE_PASSWORD).role is role
    for permission in (Permission.ACCOUNT, Permission.ADMIN):
        if not temporary and (permission is Permission.ACCOUNT or role is Role.ADMIN):
            assert authorizer.require(token, permission).role is role
        else:
            code = "PASSWORD_CHANGE_REQUIRED" if temporary else "ACCESS_DENIED"
            with pytest.raises(AuthorizationError, match=f"^{code}$"):
                authorizer.require(token, permission)


def test_current_role_wins_over_signed_role_claim_and_denial_is_audited(
    authorizer,
    issue,
    auth_schema,
    auth_config,
    auth_clock,
):
    user, grant = issue("ADMIN")
    with auth_schema.begin() as conn:
        conn.execute(update(User).where(User.id == user).values(role="STAFF"))
    now = auth_clock().timestamp()
    token = jwt.encode(
        {
            "iss": auth_config.jwt_issuer,
            "aud": auth_config.jwt_audience,
            "sub": str(user),
            "sid": str(grant.session_id),
            "iat": now,
            "exp": now + 60,
            "role": "ADMIN",
        },
        auth_config.jwt_key,
        algorithm="HS256",
        headers={"typ": "at+jwt"},
    )
    assert authorizer.require(token, Permission.ACCOUNT).role is Role.STAFF
    with pytest.raises(AuthorizationError, match="^ACCESS_DENIED$") as error:
        authorizer.require(token, Permission.ADMIN)
    secrets_absent((token, auth_config.jwt_key.hex()), str(error.value))
    with auth_schema.connect() as conn:
        assert conn.execute(
            select(
                AuditLog.actor_user_id, AuditLog.outcome, AuditLog.reason_code
            ).where(AuditLog.action == "ACCESS_DENIED")
        ).one() == (
            user,
            "DENIED",
            "ACCESS_DENIED",
        )


@pytest.mark.parametrize(
    "change", ["locked", "revoked", "idle", "absolute", "subject", "invalid"]
)
def test_invalid_session_or_credential_is_401(
    auth_http,
    auth_schema,
    auth_config,
    auth_clock,
    issue,
    change,
):
    user, grant = issue()
    token = grant.access.access_token
    with auth_schema.begin() as conn:
        if change == "locked":
            conn.execute(update(User).where(User.id == user).values(status="LOCKED"))
        if change in {"revoked", "idle", "absolute"}:
            values = {
                "revoked": dict(revoked_at=auth_clock(), revocation_reason="LOGOUT"),
                "idle": dict(
                    created_at=auth_clock() - timedelta(minutes=31),
                    last_activity_at=auth_clock() - timedelta(minutes=30),
                ),
                "absolute": dict(
                    created_at=auth_clock() - timedelta(hours=8),
                    last_activity_at=auth_clock() - timedelta(seconds=1),
                    absolute_expires_at=auth_clock(),
                ),
            }[change]
            conn.execute(
                update(AuthenticationSession)
                .where(
                    AuthenticationSession.id == grant.session_id,
                )
                .values(**values)
            )
    if change == "invalid":
        token = "invalid-synthetic-bearer"
    if change == "subject":
        now = auth_clock().timestamp()
        token = jwt.encode(
            {
                "iss": auth_config.jwt_issuer,
                "aud": auth_config.jwt_audience,
                "sub": str(uuid4()),
                "sid": str(grant.session_id),
                "iat": now,
                "exp": now + 60,
            },
            auth_config.jwt_key,
            algorithm="HS256",
            headers={"typ": "at+jwt"},
        )
    response = expect(
        auth_http.request("GET", "/api/auth/me", access=token),
        401,
        "AUTHENTICATION_REQUIRED",
    )
    assert response.headers["WWW-Authenticate"] == "Bearer"
    secrets_absent((token,), response.text)


def test_database_failure_fails_closed(auth_http, auth_schema, issue, caplog):
    _, grant = issue()
    marker = uuid4().hex

    def unavailable(*_):
        raise OperationalError(
            None, None, RuntimeError(marker), connection_invalidated=True
        )

    event.listen(auth_schema.pool, "checkout", unavailable)
    try:
        response = expect(
            auth_http.request("GET", "/api/auth/me", access=grant.access.access_token),
            503,
            "SERVICE_UNAVAILABLE",
        )
    finally:
        event.remove(auth_schema.pool, "checkout", unavailable)
    secrets_absent((marker, grant.access.access_token), response.text, caplog.text)


@pytest.mark.parametrize(
    "header,moves_idle", [(None, False), ("0", False), ("1", True)]
)
def test_idle_only_moves_after_successful_user_activity(
    auth_http, auth_schema, auth_clock, issue, header, moves_idle
):
    _, grant = issue()
    start = auth_clock()
    auth_clock.advance(timedelta(minutes=2))
    headers = {} if header is None else {"X-User-Activity": header}
    expect(
        auth_http.request(
            "GET", "/api/auth/me", access=grant.access.access_token, headers=headers
        ),
        200,
    )
    with auth_schema.connect() as conn:
        idle, absolute = conn.execute(
            select(
                AuthenticationSession.last_activity_at,
                AuthenticationSession.absolute_expires_at,
            ).where(AuthenticationSession.id == grant.session_id),
        ).one()
    assert idle == (auth_clock() if moves_idle else start)
    assert absolute == grant.absolute_expires_at


def wait_for_database_waiter(engine, holder):
    deadline = monotonic() + 4
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
        while monotonic() < deadline:
            waiting = observer.scalar(
                text(
                    "SELECT EXISTS (SELECT 1 FROM pg_stat_activity "
                    "WHERE pid <> pg_backend_pid() AND :holder = ANY(pg_blocking_pids(pid)))"
                ),
                {"holder": holder},
            )
            if waiting:
                return
            sleep(0.025)
    pytest.fail(
        "Competing transaction did not wait on the first connection", pytrace=False
    )


@pytest.mark.parametrize("revocation", ["role", "locked", "session", "restriction"])
@pytest.mark.parametrize(
    "revoke_first", [True, False], ids=["revoke-first", "mutation-first"]
)
def test_s2_write_and_revocation_are_serialized(
    authorizer, issue, auth_user, auth_schema, auth_clock, revocation, revoke_first
):
    actor, grant = issue("ADMIN")
    auth_user("ADMIN")
    target, _, _ = auth_user("STAFF")
    if revocation == "session":
        expected = "AUTHENTICATION_REQUIRED"
    elif revocation == "restriction":
        expected = "PASSWORD_CHANGE_REQUIRED"
    elif revocation == "locked":
        expected = "AUTHENTICATION_REQUIRED"
    else:
        expected = "ACCESS_DENIED"

    def revoke(conn):
        if revocation in {"role", "locked"}:
            lock_admin_guard(conn)
        conn.execute(select(User.id).where(User.id == actor).with_for_update()).one()
        if revocation == "session":
            conn.execute(
                update(AuthenticationSession)
                .where(
                    AuthenticationSession.id == grant.session_id,
                )
                .values(revoked_at=auth_clock(), revocation_reason="LOGOUT")
            )
        else:
            values = {
                "role": {"role": "STAFF"},
                "locked": {"status": "LOCKED"},
                "restriction": {"must_change_password": True},
            }[revocation]
            conn.execute(update(User).where(User.id == actor).values(**values))

    def revoke_in_other_transaction():
        with auth_schema.begin() as conn:
            revoke(conn)

    def mutate():
        return authorizer.mutation(
            grant.access.access_token,
            Permission.ADMIN,
            target_user_ids=(target, actor, target),
            protect_active_admins=revocation in {"role", "locked"},
        )

    def write(authorized):
        conn = authorized.connection
        conn.execute(
            update(User)
            .where(User.id == target)
            .values(display_name="Authorized change")
        )
        write_audit(
            conn,
            action="USER_UPDATED",
            outcome="SUCCESS",
            occurred_at=auth_clock(),
            actor_user_id=authorized.actor.user_id,
            target_user_id=target,
        )

    def attempt():
        try:
            with mutate() as authorized:
                write(authorized)
        except AuthorizationError as error:
            return error.code
        return "COMMITTED"

    with ThreadPoolExecutor(max_workers=1) as executor:
        if revoke_first:
            with auth_schema.begin() as conn:
                holder = conn.scalar(text("SELECT pg_backend_pid()"))
                revoke(conn)
                pending = executor.submit(attempt)
                wait_for_database_waiter(auth_schema, holder)
            assert pending.result(timeout=6) == expected
        else:
            with mutate() as authorized:
                holder = authorized.connection.scalar(text("SELECT pg_backend_pid()"))
                pending = executor.submit(revoke_in_other_transaction)
                wait_for_database_waiter(auth_schema, holder)
                write(authorized)
            pending.result(timeout=6)
            with pytest.raises(AuthorizationError, match=f"^{expected}$"):
                authorizer.require(grant.access.access_token, Permission.ADMIN)
    with auth_schema.connect() as conn:
        display_name = conn.scalar(select(User.display_name).where(User.id == target))
        successes = conn.scalars(
            select(AuditLog.id).where(
                AuditLog.action == "USER_UPDATED",
                AuditLog.outcome == "SUCCESS",
            )
        ).all()
    assert (display_name, len(successes)) == (
        ("Synthetic user", 0) if revoke_first else ("Authorized change", 1)
    )


def test_mutation_lock_order_includes_refresh_after_sessions(
    authorizer, issue, auth_schema
):
    actor, grant = issue("ADMIN")
    target, _ = issue("STAFF")
    locks = []

    def observe(_conn, _cursor, statement, _parameters, _context, _many):
        sql = " ".join(statement.lower().split())
        if "for update" in sql:
            locks.append(sql)

    event.listen(auth_schema, "before_cursor_execute", observe)
    try:
        with authorizer.mutation(
            grant.access.access_token,
            Permission.ADMIN,
            target_user_ids=(target, actor, target),
            protect_active_admins=True,
            lock_refresh_tokens=True,
        ):
            assert len(locks) == 4
            assert "from admin_guard" in locks[0]
            assert "order by users.id" in locks[1]
            assert "order by authentication_sessions.id" in locks[2]
            assert (
                "order by refresh_tokens.session_id, refresh_tokens.token_digest"
                in locks[3]
            )
    finally:
        event.remove(auth_schema, "before_cursor_execute", observe)


def test_jwt_expiring_while_waiting_for_user_lock_denies_mutation(
    authorizer,
    issue,
    auth_schema,
    auth_clock,
):
    actor, grant = issue("ADMIN")

    def mutate():
        with pytest.raises(AuthorizationError, match="^AUTHENTICATION_REQUIRED$"):
            with authorizer.mutation(grant.access.access_token, Permission.ADMIN):
                pytest.fail("Expired credential reached mutation body", pytrace=False)

    with ThreadPoolExecutor(max_workers=1) as executor:
        with auth_schema.begin() as connection:
            holder = connection.scalar(text("SELECT pg_backend_pid()"))
            connection.execute(
                select(User.id).where(User.id == actor).with_for_update()
            ).one()
            pending = executor.submit(mutate)
            wait_for_database_waiter(auth_schema, holder)
            auth_clock.advance(timedelta(minutes=15))
        pending.result(timeout=6)


def test_audit_failure_still_denies_and_logs_only_fixed_signal(
    authorizer,
    issue,
    auth_schema,
    caplog,
):
    _, grant = issue("STAFF")
    marker = uuid4().hex

    def broken_insert(_conn, _cursor, sql, _params, _context, _many):
        if sql.lstrip().lower().startswith("insert into audit_logs"):
            raise OperationalError(None, None, RuntimeError(marker))

    event.listen(auth_schema, "before_cursor_execute", broken_insert)
    try:
        with pytest.raises(AuthorizationError, match="^ACCESS_DENIED$") as denied:
            with authorizer.mutation(grant.access.access_token, Permission.ADMIN):
                pytest.fail("Failed audit opened a denied mutation", pytrace=False)
    finally:
        event.remove(auth_schema, "before_cursor_execute", broken_insert)
    assert "AUTH_AUDIT_WRITE_FAILED" in caplog.text
    secrets_absent((marker, grant.access.access_token), str(denied.value), caplog.text)
