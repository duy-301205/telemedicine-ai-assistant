from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import load_database_url
from app.db.probe import create_database_engine
from app.modules.readiness.router import router


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = create_database_engine(load_database_url())
    app.state.database_engine = engine
    try:
        yield
    finally:
        engine.dispose()


def create_app() -> FastAPI:
    application = FastAPI(
        title="Foundation Readiness API",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.include_router(router)
    return application


app = create_app()
