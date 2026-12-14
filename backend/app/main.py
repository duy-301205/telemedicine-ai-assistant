import multiprocessing
import os
import sys
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool

from app.core.auth_config import load_auth_config
from app.core.auth_http import install_auth_http
from app.core.auth_openapi import install_auth_openapi
from app.core.config import load_database_url
from app.db.probe import create_database_engine
from app.modules.audit.router import router as audit_router
from app.modules.authentication.router import router as auth_router
from app.modules.cases.router import router as cases_router
from app.modules.consultations.router import consultation_router, zoom_callback_router
from app.modules.consultations.router import router as doctor_report_router
from app.modules.documents.r2_storage import get_storage_provider
from app.modules.documents.router import router as documents_router
from app.modules.extraction.router import router as extraction_router
from app.modules.readiness.router import router
from app.modules.reports.router import router as report_router
from app.modules.users.router import router as users_router
from app.modules.xray.analysis import recover_startup
from app.modules.xray.images import sweep_startup
from app.modules.xray.router import router as xray_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    if app.state.auth_enabled and multiprocessing.parent_process() is not None:
        from app.core.auth_config import AuthConfigurationError

        raise AuthConfigurationError(
            "AUTH_WORKERS: child worker processes are unsupported"
        )
    if (
        app.state.auth_enabled
        and os.environ.get("TELEMEDICINE_BACKEND_SINGLE_WORKER") != "1"
    ):
        from app.core.auth_config import AuthConfigurationError

        raise AuthConfigurationError(
            "AUTH_WORKERS: use the managed single-worker entrypoint"
        )
    database_url = load_database_url()
    if app.state.auth_enabled:
        load_auth_config()
    engine = create_database_engine(database_url)
    app.state.database_engine = engine
    try:
        if app.state.auth_enabled:
            await run_in_threadpool(recover_startup, engine, lambda: datetime.now(UTC))
        if (
            app.state.auth_enabled
            and get_storage_provider() == "local"
            and os.environ.get("X_RAY_STORAGE_ROOT")
        ):
            await run_in_threadpool(sweep_startup, engine)
        yield
    finally:
        app.state.auth_runtime = None
        engine.dispose()


def create_app(*, enable_auth: bool = False) -> FastAPI:
    """Keep a Foundation-only factory profile for its standalone contract."""
    application = FastAPI(
        title="Foundation Readiness API",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.state.auth_enabled = enable_auth
    install_auth_http(application)
    application.include_router(router)
    if enable_auth:
        application.include_router(auth_router)
        application.include_router(users_router)
        application.include_router(audit_router)
        application.include_router(cases_router)
        application.include_router(documents_router)
        application.include_router(extraction_router)
        application.include_router(xray_router)
        application.include_router(report_router)
        application.include_router(doctor_report_router)
        application.include_router(consultation_router)
        application.include_router(zoom_callback_router)
        install_auth_openapi(application)
    return application


def load_app_config() -> None:
    """Validate all service configuration before Uvicorn starts serving requests."""
    load_database_url()
    load_auth_config()


def validate_uvicorn_workers(workers: int | None) -> None:
    """Reject multi-worker Uvicorn before any worker can serve auth requests."""
    if workers not in (None, 1):
        from app.core.auth_config import AuthConfigurationError

        raise AuthConfigurationError("AUTH_WORKERS: only one worker is supported")


def validate_cli_worker_args(args: list[str]) -> None:
    """Catch Uvicorn CLI worker switches before they can start worker processes."""
    for index, arg in enumerate(args):
        if arg.startswith("--workers="):
            value = arg.partition("=")[2]
        elif arg == "--workers":
            value = args[index + 1] if index + 1 < len(args) else ""
        else:
            continue
        if value != "1":
            from app.core.auth_config import AuthConfigurationError

            raise AuthConfigurationError("AUTH_WORKERS: only one worker is supported")


def _server_bind() -> tuple[str, int]:
    host = os.environ.get("HOST", "127.0.0.1").strip() or "127.0.0.1"
    raw_port = os.environ.get("PORT", "8000").strip()
    try:
        port = int(raw_port)
    except ValueError:
        raise ValueError(f"PORT: invalid port {raw_port!r}") from None
    if not 1 <= port <= 65535:
        raise ValueError(f"PORT: out of range {port}")
    return host, port


def main() -> None:
    """Supported production entrypoint: exactly one Uvicorn worker."""
    import uvicorn

    validate_cli_worker_args(sys.argv[1:])
    host, port = _server_bind()

    config = uvicorn.Config(
        "app.main:app",
        access_log=False,
        host=host,
        port=port,
        workers=1,
        proxy_headers=False,
        factory=False,
        lifespan="on",
    )
    validate_uvicorn_workers(config.workers)
    load_app_config()
    os.environ["TELEMEDICINE_BACKEND_SINGLE_WORKER"] = "1"
    uvicorn.Server(config).run()


app = create_app(enable_auth=True)


def cli() -> None:
    """Public script dispatcher for the supported single-worker server."""
    import sys

    validate_cli_worker_args(sys.argv[1:])
    main()


if __name__ == "__main__":
    cli()
