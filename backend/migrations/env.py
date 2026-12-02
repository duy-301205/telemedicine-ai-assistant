from alembic import context
from alembic.util import CommandError

from app.core.config import DatabaseConfigurationError, load_database_url
from app.db.probe import create_database_engine


def run_migrations() -> None:
    url = load_database_url()
    if context.is_offline_mode():
        context.configure(url=url, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = create_database_engine(url)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


try:
    run_migrations()
except DatabaseConfigurationError:
    raise CommandError("Invalid DATABASE_URL.") from None
except Exception:
    # Driver and migration exceptions can contain values from the connection URL.
    raise CommandError("Database migration failed.") from None
