import os

from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError


class DatabaseConfigurationError(RuntimeError):
    """A missing or invalid database environment variable."""


def load_database_url() -> URL:
    raw_url = os.getenv("DATABASE_URL")
    if raw_url:
        try:
            url = make_url(raw_url)
        except (ArgumentError, ValueError):
            pass
        else:
            if (
                url.drivername == "postgresql+psycopg"
                and url.database
                and not url.query.keys() & {"connect_timeout", "options", "dbname"}
            ):
                return url
    raise DatabaseConfigurationError("DATABASE_URL")
