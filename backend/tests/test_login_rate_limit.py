import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event, Lock

import httpx
import pytest
from pwdlib import PasswordHash
from sqlalchemy import event

from app.core.auth_config import load_auth_config
from tests.auth_fixtures import expect

pytest_plugins = ("tests.auth_fixtures",)


def test_a1_3_pair_block_boundary_and_a1_7_normalization(
    auth_http, auth_user, auth_clock
):
    _, email, password = auth_user()
    for attempt in range(5):
        address = f" {email.upper()} " if attempt % 2 else email
        expect(auth_http.login(address, password + "x"), 401, "INVALID_CREDENTIALS")
    for _ in range(3):
        response = expect(auth_http.login(email, password), 429)
        assert int(response.headers["Retry-After"]) == 900
    expect(auth_http.login(email, password, peer="192.0.2.2"), 200)
    auth_clock.advance(timedelta(minutes=15) - timedelta(seconds=1))
    assert expect(auth_http.login(email, password), 429).headers["Retry-After"] == "1"
    auth_clock.advance(timedelta(seconds=1))
    expect(auth_http.login(email, password), 200)


@pytest.mark.parametrize("reset", ["window", "success"])
def test_a1_7_pair_history_reset(auth_http, auth_user, auth_clock, reset):
    _, email, password = auth_user()
    for _ in range(4):
        expect(auth_http.login(email, password + "x"), 401)
    if reset == "window":
        auth_clock.advance(timedelta(minutes=15))
    else:
        expect(auth_http.login(email, password), 200)
    for _ in range(5):
        expect(auth_http.login(email, password + "x"), 401)
    expect(auth_http.login(email, password), 429)


def test_a1_8_source_threshold_includes_blocked_pairs_and_invalid_emails(
    auth_http, auth_user
):
    _, email, password = auth_user()
    for _ in range(5):
        expect(auth_http.login(email, password + "x"), 401)
    expect(auth_http.login(email, password), 429)
    expect(auth_http.login("invalid", password), 422)
    for index in range(53):
        expect(auth_http.login(f"absent-{index}@example.com", password), 401)
    present = expect(auth_http.login(email, password), 429)
    absent = expect(auth_http.login("new@example.com", password), 429)
    assert present.json() == absent.json()
    assert present.headers["Retry-After"] == absent.headers["Retry-After"] == "900"
    expect(auth_http.login(email, password, peer="192.0.2.77"), 200)


@pytest.mark.parametrize("trusted", [False, True])
def test_forwarded_addresses_only_count_from_trusted_peer(
    auth_http,
    auth_user,
    auth_env,
    trusted,
):
    if trusted:
        auth_env["AUTH_TRUSTED_PROXY_IPS"] = "192.0.2.1"
        auth_http.app.state.auth_config = load_auth_config(auth_env)
    _, email, password = auth_user()
    for index in range(5):
        expect(
            auth_http.login(
                email,
                password + "x",
                headers={"X-Forwarded-For": f"198.51.100.{index + 1}"},
            ),
            401,
        )
    expect(
        auth_http.login(email, password, headers={"X-Forwarded-For": "198.51.100.9"}),
        200 if trusted else 429,
    )


def test_trusted_proxy_invalid_chain_falls_back_to_peer(auth_http, auth_user, auth_env):
    auth_env["AUTH_TRUSTED_PROXY_IPS"] = "192.0.2.1"
    auth_http.app.state.auth_config = load_auth_config(auth_env)
    _, email, password = auth_user()
    for i in range(5):
        expect(
            auth_http.login(
                email,
                password + "x",
                headers={"X-Forwarded-For": f"198.51.100.{i + 1}, 192.0.2.5"},
            ),
            401,
        )
    expect(auth_http.login(email, password), 429)


@pytest.mark.parametrize("streamed", [False, True])
@pytest.mark.parametrize("size", [16384, 16385])
def test_s3_login_body_limit(auth_http, auth_user, size, streamed):
    _, email, password = auth_user()
    body = json.dumps({"email": email, "password": password}).encode()
    body = body.ljust(size)

    async def send_stream():
        async def chunks():
            for index in range(0, size, 1024):
                yield body[index : index + 1024]

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(
                app=auth_http.app, client=("192.0.2.1", 50000)
            ),
            base_url=auth_http.origin,
        ) as client:
            return await client.post(
                "/api/auth/login",
                content=chunks(),
                headers={
                    "Content-Type": "application/json",
                    "Origin": auth_http.origin,
                    "X-CSRF-Protection": "1",
                },
            )

    response = (
        asyncio.run(send_stream())
        if streamed
        else auth_http.request(
            "POST",
            "/api/auth/login",
            content=body,
            headers={"Content-Type": "application/json"},
        )
    )
    expect(
        response,
        413 if size > 16384 else 200,
        "LOGIN_BODY_TOO_LARGE" if size > 16384 else None,
    )
    assert ("Content-Length" in response.request.headers) is not streamed


def test_s3_verifier_saturation_is_immediate_and_releases_slots(
    auth_http,
    auth_user,
    auth_schema,
    monkeypatch,
):
    _, email, password = auth_user()
    hold = Event()
    saturated = Event()
    guard = Lock()
    active = 0
    peak = 0
    pair_statements = 0
    original = PasswordHash.verify

    def blocked_verify(self, candidate, digest):
        nonlocal active, peak
        with guard:
            active += 1
            peak = max(peak, active)
            if active == 4:
                saturated.set()
        try:
            if not hold.wait(10):
                raise RuntimeError("Test verifier release timeout")
            return original(self, candidate, digest)
        finally:
            with guard:
                active -= 1

    monkeypatch.setattr(PasswordHash, "verify", blocked_verify)

    def observe_pair(_conn, _cursor, statement, params, _ctx, _many):
        nonlocal pair_statements
        if (
            "login_rate_" in statement.lower()
            and "PAIR" in (str(params) + statement).upper()
        ):
            with guard:
                pair_statements += 1

    def send(index):
        return auth_http.login(email, password, peer=f"192.0.2.{index + 1}")

    event.listen(auth_schema, "before_cursor_execute", observe_pair)
    try:
        with ThreadPoolExecutor(max_workers=16) as pool:
            waiting = [pool.submit(send, index) for index in range(4)]
            try:
                assert saturated.wait(8), "Four requests did not reach the verifier"
                before = pair_statements
                assert before > 0, "PAIR SQL probe did not observe admitted requests"
                rejected = [pool.submit(send, index) for index in range(4, 16)]
                for request in rejected:
                    expect(request.result(timeout=5), 503, "SERVICE_UNAVAILABLE")
                assert pair_statements == before
            finally:
                hold.set()
            for request in waiting:
                expect(request.result(timeout=10), 200)
    finally:
        event.remove(auth_schema, "before_cursor_execute", observe_pair)
    assert peak == 4
    expect(send(16), 200)


def test_s3_eight_login_slots_and_cancellation_release(auth_http, auth_user):
    _, email, password = auth_user()
    encoded = json.dumps({"email": email, "password": password}).encode()

    async def exercise():
        hold = asyncio.Event()
        entered = [asyncio.Event() for _ in range(8)]

        async def send(index):
            async def body():
                if index < 8:
                    entered[index].set()
                    await hold.wait()
                yield encoded

            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(
                    app=auth_http.app,
                    client=(f"192.0.2.{index + 1}", 50000),
                ),
                base_url=auth_http.origin,
            ) as client:
                return await client.post(
                    "/api/auth/login",
                    content=body(),
                    headers={
                        "Content-Type": "application/json",
                        "Origin": auth_http.origin,
                        "X-CSRF-Protection": "1",
                    },
                )

        tasks = [asyncio.create_task(send(index)) for index in range(8)]
        try:
            await asyncio.wait_for(
                asyncio.gather(*(flag.wait() for flag in entered)), 2
            )
            rejected = await asyncio.wait_for(
                asyncio.gather(*(send(index) for index in range(8, 16))),
                2,
            )
            for response in rejected:
                expect(response, 503, "SERVICE_UNAVAILABLE")
            tasks[0].cancel()
            with pytest.raises(asyncio.CancelledError):
                await tasks[0]
            expect(await asyncio.wait_for(send(16), 2), 200)
        finally:
            hold.set()
            await asyncio.gather(*tasks, return_exceptions=True)

    asyncio.run(exercise())


def test_s3_verifier_error_releases_budget(auth_http, auth_user, auth_env, monkeypatch):
    auth_env["AUTH_VERIFIER_SLOTS"] = "1"
    auth_http.app.state.auth_config = load_auth_config(auth_env)
    _, email, password = auth_user()

    def broken_verifier(*_args, **_kwargs):
        raise RuntimeError("Synthetic verification failure")

    with monkeypatch.context() as patch:
        patch.setattr(PasswordHash, "verify", broken_verifier)
        expect(auth_http.login(email, password), 503, "SERVICE_UNAVAILABLE")
    expect(auth_http.login(email, password), 200)
