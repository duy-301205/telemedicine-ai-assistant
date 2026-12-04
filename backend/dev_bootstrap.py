"""Create the configured local development ADMIN once, if none exists."""

import os

from sqlalchemy import text

from app.core.config import load_database_url
from app.db.probe import create_database_engine
from app.modules.authentication.cli import bootstrap_admin


def main() -> None:
    engine = create_database_engine(load_database_url())
    try:
        with engine.connect() as connection:
            exists = connection.execute(
                text("SELECT EXISTS (SELECT 1 FROM users WHERE role = 'ADMIN')")
            ).scalar_one()
        if exists:
            print("Local ADMIN already exists; skipping bootstrap.")
            return

        bootstrap_admin(
            engine,
            email=os.environ["DEV_ADMIN_EMAIL"],
            password=os.environ["DEV_ADMIN_PASSWORD"],
        )
        print("Created local ADMIN; change the temporary password after login.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
