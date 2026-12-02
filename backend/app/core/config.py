import os

from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

SSL_MODES = {"disable", "allow", "prefer", "require", "verify-ca", "verify-full"}
CONNECTION_OPTIONS = {"sslmode", "application_name"}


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
                and url.database.strip()
                and (url.port is None or 1 <= url.port <= 65535)
                and all(
                    "\x00" not in field
                    for field in (url.host, url.database, url.username, url.password)
                    if field is not None
                )
                and url.query.keys() <= CONNECTION_OPTIONS
                and all(
                    isinstance(value, str) and "\x00" not in value
                    for value in url.query.values()
                )
                and url.query.get("sslmode", "prefer") in SSL_MODES
            ):
                return url
    raise DatabaseConfigurationError("DATABASE_URL")
