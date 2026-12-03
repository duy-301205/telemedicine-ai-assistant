import getpass
import sys
import warnings
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import DatabaseConfigurationError, load_database_url
from app.db.auth_models import User
from app.db.probe import create_database_engine
from app.modules.audit.service import AuditWriteError, write_audit
from app.modules.authentication.credentials import (
    CredentialServiceError,
    CredentialValidationError,
    build_user_credentials,
)
from app.modules.users.admin_guard import AdminGuardError, lock_admin_guard

_USAGE = "Usage: python -m app.modules.authentication.cli bootstrap-admin"


def bootstrap_admin(engine: Engine, *, email: str, password: str) -> UUID:
    fields = build_user_credentials(
        email, password, temporary=True, display_name="Administrator"
    )
    user_id = uuid4()
    try:
        with engine.connect().execution_options(
            isolation_level="READ COMMITTED"
        ) as conn:
            with conn.begin():
                guard = lock_admin_guard(conn)
                if guard.has_admin():
                    raise AdminGuardError("ALREADY_BOOTSTRAPPED")
                now: datetime = conn.scalar(select(func.clock_timestamp()))
                conn.execute(
                    User.__table__.insert().values(
                        id=user_id,
                        email=fields.email,
                        display_name="Administrator",
                        password_hash=fields.password_hash,
                        must_change_password=fields.must_change_password,
                        role="ADMIN",
                        status="ACTIVE",
                        created_at=now,
                        updated_at=now,
                    )
                )
                write_audit(
                    conn,
                    action="BOOTSTRAP",
                    outcome="SUCCESS",
                    occurred_at=now,
                    actor_kind="OPERATOR",
                    target_user_id=user_id,
                )
    except (SQLAlchemyError, AuditWriteError):
        raise AdminGuardError("SERVICE_UNAVAILABLE") from None
    return user_id


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args in (["-h"], ["--help"]):
        print(_USAGE)
        return 0
    if args != ["bootstrap-admin"]:
        print(_USAGE, file=sys.stderr)
        return 2
    try:
        url = load_database_url()
        email = input("Administrator email: ")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("Temporary password: ")
        engine = create_database_engine(url)
        try:
            bootstrap_admin(engine, email=email, password=password)
        finally:
            engine.dispose()
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning, OSError):
        print("Bootstrap cancelled or secure input unavailable.", file=sys.stderr)
        return 1
    except CredentialValidationError:
        print("Bootstrap credential policy rejected the input.", file=sys.stderr)
        return 1
    except AdminGuardError as error:
        if error.code == "ALREADY_BOOTSTRAPPED":
            print("An administrator already exists.", file=sys.stderr)
        else:
            print("Bootstrap could not be confirmed.", file=sys.stderr)
        return 1
    except (DatabaseConfigurationError, CredentialServiceError, SQLAlchemyError):
        print("Bootstrap could not be confirmed.", file=sys.stderr)
        return 1
    print("Administrator created. Password change is required.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
