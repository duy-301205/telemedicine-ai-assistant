import os

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool, QueuePool


def _positive_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    value = int(raw.strip())
    if value < 0:
        raise ValueError(f"{name} must be non-negative")
    return value


def create_database_engine(url: URL) -> Engine:
    connect_timeout = _positive_int("DB_CONNECT_TIMEOUT", 2) or 2
    statement_timeout_ms = _positive_int("DB_STATEMENT_TIMEOUT_MS", 1000)
    pool_size = _positive_int("DB_POOL_SIZE", 0)

    connect_args: dict[str, object] = {"connect_timeout": connect_timeout}
    if statement_timeout_ms > 0:
        connect_args["options"] = f"-c statement_timeout={statement_timeout_ms}"

    if pool_size > 0:
        return create_engine(
            url,
            poolclass=QueuePool,
            pool_size=pool_size,
            max_overflow=2,
            pool_pre_ping=True,
            pool_recycle=300,
            connect_args=connect_args,
            hide_parameters=True,
        )

    return create_engine(
        url,
        poolclass=NullPool,
        connect_args=connect_args,
        hide_parameters=True,
    )


def check_database(engine: Engine) -> bool:
    try:
        with engine.connect() as connection:
            return connection.execute(text("SELECT 1")).scalar_one() == 1
    except DBAPIError:
        return False
