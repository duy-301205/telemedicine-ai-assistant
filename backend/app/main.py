from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.auth_http import install_auth_http
from app.core.auth_openapi import install_auth_openapi
from app.core.config import load_database_url
from app.db.probe import create_database_engine
from app.modules.audit.router import router as audit_router
from app.modules.authentication.router import router as auth_router
from app.modules.readiness.router import router
from app.modules.users.router import router as users_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = create_database_engine(load_database_url())
    app.state.database_engine = engine
    try:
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
    install_auth_http(application)
    application.include_router(router)
    if enable_auth:
        application.include_router(auth_router)
        application.include_router(users_router)
        application.include_router(audit_router)
        install_auth_openapi(application)
    return application


app = create_app(enable_auth=True)
