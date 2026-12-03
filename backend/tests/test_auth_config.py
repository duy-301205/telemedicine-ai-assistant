import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.core.auth_config import (
    MAX_LOGIN_SLOTS,
    MAX_VERIFIER_SLOTS,
    AuthConfigurationError,
    load_auth_config,
)

pytest_plugins = ("tests.auth_fixtures",)


def test_supported_topology_is_single_worker_with_fixed_instance_budgets(auth_env):
    config = load_auth_config(auth_env)
    assert config.workers == 1
    assert config.login_slots == MAX_LOGIN_SLOTS == 8
    assert config.verifier_slots == MAX_VERIFIER_SLOTS == 4


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("AUTH_WORKERS", "2"),
        ("AUTH_WORKERS", "0"),
        ("AUTH_LOGIN_SLOTS", "9"),
        ("AUTH_VERIFIER_SLOTS", "5"),
    ],
)
def test_unsupported_worker_or_budget_configuration_fails_closed(auth_env, name, value):
    auth_env[name] = value
    with pytest.raises(AuthConfigurationError, match=f"^{name}:"):
        load_auth_config(auth_env)


def test_auth_workers_cannot_be_increased_by_process_environment(auth_env, monkeypatch):
    auth_env.update(AUTH_WORKERS="2")
    with pytest.raises(AuthConfigurationError, match="^AUTH_WORKERS:"):
        load_auth_config(auth_env)


def test_supported_runtime_entrypoint_disables_uvicorn_proxy_reinterpretation(
    monkeypatch,
):
    from app import main

    captured = {}

    class Config:
        def __init__(self, app, **kwargs):
            captured.update(app=app, **kwargs)
            self.workers = kwargs.get("workers", 1)

    class Server:
        def __init__(self, config):
            captured["server_config"] = config

        def run(self):
            captured["ran"] = True

    monkeypatch.setattr(main, "load_app_config", lambda: None)
    monkeypatch.setattr("uvicorn.Config", Config)
    monkeypatch.setattr("uvicorn.Server", Server)
    main.main()
    assert captured["app"] == "app.main:app"
    assert captured["workers"] == 1
    assert captured["proxy_headers"] is False
    assert captured["ran"] is True


@pytest.mark.parametrize(
    "args", [["--workers", "2"], ["--workers=2"], ["--workers", "0"]]
)
def test_cli_worker_mismatch_is_rejected_before_server_start(args):
    from app.main import validate_cli_worker_args

    with pytest.raises(AuthConfigurationError, match="^AUTH_WORKERS:"):
        validate_cli_worker_args(args)


def test_raw_uvicorn_entrypoint_fails_auth_app_startup_before_serving(
    monkeypatch, auth_env
):
    from app import main

    app = main.create_app(enable_auth=True)
    monkeypatch.delenv("TELEMEDICINE_BACKEND_SINGLE_WORKER", raising=False)
    with pytest.raises(AuthConfigurationError, match="managed single-worker"):
        asyncio.run(main.lifespan(app).__aenter__())


def test_uvicorn_child_worker_is_rejected_even_with_entrypoint_marker(
    monkeypatch, auth_env
):
    from app import main

    app = main.create_app(enable_auth=True)
    monkeypatch.setenv("TELEMEDICINE_BACKEND_SINGLE_WORKER", "1")
    monkeypatch.setattr(main.multiprocessing, "parent_process", lambda: object())
    with pytest.raises(AuthConfigurationError, match="child worker processes"):
        asyncio.run(main.lifespan(app).__aenter__())


def test_raw_uvicorn_multiple_worker_setting_is_rejected():
    from app.main import validate_uvicorn_workers

    with pytest.raises(AuthConfigurationError, match="^AUTH_WORKERS:"):
        validate_uvicorn_workers(2)


def test_managed_entrypoint_rejects_multiworker_switch_in_subprocess():
    backend = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "app.main",
            "--workers",
            "2",
        ],
        cwd=backend,
        env={**os.environ, "TELEMEDICINE_BACKEND_SINGLE_WORKER": ""},
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "only one worker is supported" in output
