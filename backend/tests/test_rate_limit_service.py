import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import timedelta
from threading import Event, Lock
from time import monotonic, process_time

import httpx
import pytest
from fastapi import Request
from pwdlib import PasswordHash
from sqlalchemy import event, select, text

from app.core.auth_config import load_auth_config
from app.db.auth_models import LoginRateState, User
from app.modules.authentication.credentials import verify_password
from app.modules.authentication.rate_limit import LoginLimiter, LoginRejection, _key
from tests import test_login_rate_limit as test_first
from tests.auth_fixtures import expect, simultaneous

pytest_plugins = ("tests.auth_fixtures",)

# Run the approved cases against a test-only route that wires the T015 boundary.
test_a1_3_pair_block_boundary_and_a1_7_normalization = (
    test_first.test_a1_3_pair_block_boundary_and_a1_7_normalization
)
test_a1_7_pair_history_reset = test_first.test_a1_7_pair_history_reset
test_a1_8_source_threshold_includes_blocked_pairs_and_invalid_emails = (
    test_first.test_a1_8_source_threshold_includes_blocked_pairs_and_invalid_emails
)
test_forwarded_addresses_only_count_from_trusted_peer = (
    test_first.test_forwarded_addresses_only_count_from_trusted_peer
)
test_trusted_proxy_invalid_chain_falls_back_to_peer = (
    test_first.test_trusted_proxy_invalid_chain_falls_back_to_peer
)
test_s3_login_body_limit = test_first.test_s3_login_body_limit
test_s3_eight_login_slots_and_cancellation_release = (
    test_first.test_s3_eight_login_slots_and_cancellation_release
)
test_s3_verifier_error_releases_budget = (
    test_first.test_s3_verifier_error_releases_budget
)


def test_s3_verifier_saturation_is_immediate_and_releases_slots(
    auth_http,
    auth_user,
    auth_schema,
    monkeypatch,
):
    lock = Lock()
    active = 0
    peak = 0

    def checkout(*_):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(active, peak)

    def checkin(*_):
        nonlocal active
        with lock:
            active -= 1

    event.listen(auth_schema, "checkout", checkout)
    event.listen(auth_schema, "checkin", checkin)
    started = process_time()
    try:
        test_first.test_s3_verifier_saturation_is_immediate_and_releases_slots(
            auth_http,
            auth_user,
            auth_schema,
            monkeypatch,
        )
        assert active == 0
        assert 4 <= peak <= 8
        print(f"S3 peak checkout={peak}; CPU seconds={process_time() - started:.3f}")
    finally:
        event.remove(auth_schema, "checkout", checkout)
        event.remove(auth_schema, "checkin", checkin)


@pytest.fixture
def auth_http(auth_http_unseeded, auth_schema, auth_clock):
    app = auth_http_unseeded.app
    lock = Lock()
    limiter = None

    def verify(connection, email, password):
        result = connection.execute(
            select(User.password_hash, User.status).where(User.email == email),
        ).one_or_none()
        stored = result.password_hash if result and result.status == "ACTIVE" else None
        return {"verified": True} if verify_password(password, stored).valid else None

    @app.post("/api/auth/login")
    async def login(request: Request):
        nonlocal limiter
        with lock:
            if limiter is None:
                limiter = LoginLimiter(
                    auth_schema, app.state.auth_config, clock=lambda _: auth_clock()
                )
        return await limiter.handle_login(request, verify)

    return auth_http_unseeded


def test_unknown_and_locked_login_are_indistinguishable(auth_http, auth_user):
    _, active, password = auth_user()
    _, locked, locked_password = auth_user(status="LOCKED")
    denied = [
        expect(
            auth_http.login("absent@example.com", password), 401, "INVALID_CREDENTIALS"
        ),
        expect(auth_http.login(locked, locked_password), 401, "INVALID_CREDENTIALS"),
        expect(auth_http.login(active, password + "x"), 401, "INVALID_CREDENTIALS"),
    ]
    assert denied[0].json() == denied[1].json() == denied[2].json()


def test_pair_updates_are_atomic_on_independent_connections(auth_config, auth_schema):
    limiter = LoginLimiter(auth_schema, auth_config)
    seen_connections = set()
    guard = Lock()

    def reject(connection, *_):
        with guard:
            seen_connections.add(connection.scalar(text("SELECT pg_backend_pid()")))
        return None

    def attempt():
        with pytest.raises(LoginRejection) as error:
            limiter.authenticate(
                "192.0.2.1", "fixture@example.com", "synthetic", reject
            )
        return error.value.code

    assert [attempt() for _ in range(3)] == ["INVALID_CREDENTIALS"] * 3
    assert simultaneous(attempt, attempt) == ["INVALID_CREDENTIALS"] * 2
    assert attempt() == "LOGIN_RATE_LIMITED"
    with auth_schema.connect() as conn:
        assert (
            conn.scalar(
                text("SELECT count(*) FROM login_rate_events WHERE scope='PAIR'")
            )
            == 5
        )
    assert len(seen_connections) >= 2


def test_source_updates_and_blocks_atomically_on_60th_request(auth_config, auth_schema):
    limiter = LoginLimiter(auth_schema, auth_config)

    def attempt():
        with pytest.raises(LoginRejection) as error:
            limiter.authenticate(
                "192.0.2.1", "invalid-email", "synthetic", lambda *_: None
            )
        return error.value.code

    assert [attempt() for _ in range(59)] == ["VALIDATION_ERROR"] * 59
    assert sorted(simultaneous(attempt, attempt)) == [
        "LOGIN_RATE_LIMITED",
        "VALIDATION_ERROR",
    ]
    with auth_schema.connect() as conn:
        assert (
            conn.scalar(
                text("SELECT count(*) FROM login_rate_events WHERE scope='SOURCE'")
            )
            == 60
        )
        assert (
            conn.scalar(
                text("SELECT count(*) FROM login_rate_state WHERE scope='PAIR'")
            )
            == 0
        )


def test_retry_after_combines_scopes_and_expired_windows_reset(
    auth_config, auth_schema, auth_clock
):
    limiter = LoginLimiter(auth_schema, auth_config, clock=lambda _: auth_clock())

    def attempt(email):
        with pytest.raises(LoginRejection) as rejection:
            limiter.authenticate("192.0.2.1", email, "synthetic", lambda *_: None)
        return rejection.value

    for _ in range(60):
        attempt("invalid-email")
    with auth_schema.begin() as conn:
        conn.execute(
            LoginRateState.__table__.update().values(
                blocked_until=auth_clock() + timedelta(seconds=120),
            )
        )
    # A pair may already have a later cooldown than this simulated source state.
    address = "fixture@example.com"
    with auth_schema.begin() as conn:
        conn.execute(
            LoginRateState.__table__.insert().values(
                scope="PAIR",
                key_digest=_key(auth_config, "PAIR", "192.0.2.1", address),
                blocked_until=auth_clock() + timedelta(seconds=241, milliseconds=10),
                cleanup_after=auth_clock() + timedelta(minutes=15),
            )
        )
    assert attempt(address).retry_after == 242
    auth_clock.advance(timedelta(seconds=120))
    assert attempt(address).retry_after == 122
    auth_clock.advance(timedelta(seconds=121, milliseconds=10))
    assert attempt(address).code == "INVALID_CREDENTIALS"
    with auth_schema.connect() as conn:
        assert (
            conn.scalar(
                text("SELECT count(*) FROM login_rate_events WHERE scope='SOURCE'")
            )
            == 2
        )


def test_lock_wait_timeout_returns_503_and_releases_connection(
    auth_http, auth_schema, auth_user
):
    _, email, password = auth_user()
    expect(auth_http.login(email, password), 200)
    with auth_schema.begin() as conn:
        conn.execute(
            text("SELECT * FROM login_rate_state WHERE scope='SOURCE' FOR UPDATE")
        )
        with ThreadPoolExecutor(max_workers=1) as executor:
            response = executor.submit(auth_http.login, email, password).result(
                timeout=4
            )
        expect(response, 503, "SERVICE_UNAVAILABLE")
    expect(auth_http.login(email, password), 200)


def test_verifier_saturation_never_checks_out_pair(auth_config, auth_schema):
    limiter = LoginLimiter(auth_schema, auth_config)
    checkouts = 0

    def checked_out(*_):
        nonlocal checkouts
        checkouts += 1

    event.listen(auth_schema, "checkout", checked_out)
    try:
        with ExitStack() as stack:
            for _ in range(4):
                stack.enter_context(limiter.verifier())
            with pytest.raises(LoginRejection) as error:
                limiter.authenticate(
                    "192.0.2.1", "fixture@example.com", "synthetic", lambda *_: True
                )
        assert error.value.code == "SERVICE_UNAVAILABLE"
        assert checkouts == 1  # SOURCE only
    finally:
        event.remove(auth_schema, "checkout", checked_out)


def test_source_groups_ipv6_by_64_and_coalesces_mapped_ipv4(auth_http, auth_user):
    _, email, password = auth_user()
    for index in range(5):
        expect(
            auth_http.login(email, password + "x", peer=f"2001:db8:1:2::{index + 1}"),
            401,
        )
    expect(auth_http.login(email, password, peer="2001:db8:1:2::99"), 429)
    expect(auth_http.login(email, password, peer="2001:db8:1:3::1"), 200)
    for _ in range(5):
        expect(auth_http.login(email, password + "x", peer="::ffff:192.0.2.1"), 401)
    expect(auth_http.login(email, password, peer="192.0.2.1"), 429)


def test_body_read_timeout_and_resource_recovery(auth_http, auth_user):
    async def scenario():
        async def delayed_body():
            await asyncio.sleep(30)
            yield b"{}"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=auth_http.app), base_url=auth_http.origin
        ) as client:
            started = monotonic()
            timeout_response = await asyncio.wait_for(
                client.post(
                    "/api/auth/login",
                    content=delayed_body(),
                    headers={
                        "Origin": auth_http.origin,
                        "X-CSRF-Protection": "1",
                        "Content-Type": "application/json",
                    },
                ),
                9,
            )
            assert 4.8 <= monotonic() - started < 9
            expect(timeout_response, 503, "SERVICE_UNAVAILABLE")

    asyncio.run(scenario())
    _, email, password = auth_user()
    expect(auth_http.login(email, password), 200)


@pytest.mark.parametrize("media_type", ["application/json", "text/plain"])
def test_invalid_protocol_or_json_does_not_open_rate_transaction(
    auth_http, auth_schema, media_type
):
    expect(
        auth_http.request(
            "POST",
            "/api/auth/login",
            content=b"{",
            headers={"Content-Type": media_type},
        ),
        422,
        "VALIDATION_ERROR",
    )
    with auth_schema.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM login_rate_state")) == 0


def test_cancelled_request_retains_slots_until_native_verifier_finishes(
    auth_http,
    auth_user,
    auth_env,
    monkeypatch,
):
    auth_env.update(AUTH_LOGIN_SLOTS="1", AUTH_VERIFIER_SLOTS="1")
    auth_http.app.state.auth_config = load_auth_config(auth_env)
    _, email, password = auth_user()
    entered, release = Event(), Event()
    original = PasswordHash.verify

    def held_verify(self, candidate, encoded):
        entered.set()
        if not release.wait(8):
            raise RuntimeError("Test verifier release timed out")
        return original(self, candidate, encoded)

    monkeypatch.setattr(PasswordHash, "verify", held_verify)

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=auth_http.app), base_url=auth_http.origin
        ) as client:

            async def send():
                return await client.post(
                    "/api/auth/login",
                    json={"email": email, "password": password},
                    headers={"Origin": auth_http.origin, "X-CSRF-Protection": "1"},
                )

            running = asyncio.create_task(send())
            try:
                assert await asyncio.to_thread(entered.wait, 4)
                running.cancel()
                expect(await asyncio.wait_for(send(), 3), 503, "SERVICE_UNAVAILABLE")
                assert not running.done()
            finally:
                release.set()
                with pytest.raises(asyncio.CancelledError):
                    await running
            expect(await send(), 200)

    asyncio.run(run())
