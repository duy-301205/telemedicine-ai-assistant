from sqlalchemy.engine import Engine

from app.db.probe import check_database

READY = {"status": "ready"}
NOT_READY = {"status": "not_ready", "code": "DATABASE_UNAVAILABLE"}


def read_status(engine: Engine) -> dict[str, str]:
    return READY if check_database(engine) else NOT_READY
