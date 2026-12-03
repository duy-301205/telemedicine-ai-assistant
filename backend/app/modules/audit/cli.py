import sys
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, or_, select, tuple_
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import DatabaseConfigurationError, load_database_url
from app.db.auth_models import (
    AuditLog,
    AuthenticationSession,
    LoginRateEvent,
    LoginRateState,
    RefreshToken,
    User,
)
from app.db.probe import create_database_engine
from app.modules.audit.service import AUDIT_RETENTION

_BATCH_SIZE = 250
_USAGE = "Usage: python -m app.modules.audit.cli cleanup"


def utc_now() -> datetime:
    return datetime.now(UTC)


def _audit_batch(conn: Connection, now: datetime, size: int) -> int:
    ids = (
        select(AuditLog.id)
        .where(AuditLog.occurred_at <= now - AUDIT_RETENTION)
        .order_by(
            AuditLog.occurred_at,
            AuditLog.id,
        )
        .limit(size)
        .with_for_update(skip_locked=True)
    )
    return conn.execute(delete(AuditLog).where(AuditLog.id.in_(ids))).rowcount


def _session_batch(conn: Connection, now: datetime, size: int) -> int:
    candidates = conn.execute(
        select(AuthenticationSession.id, AuthenticationSession.user_id)
        .where(AuthenticationSession.absolute_expires_at <= now)
        .order_by(AuthenticationSession.absolute_expires_at, AuthenticationSession.id)
        .limit(size),
    ).all()
    if not candidates:
        return 0
    users = conn.scalars(
        select(User.id)
        .where(User.id.in_({row.user_id for row in candidates}))
        .order_by(User.id)
        .with_for_update(skip_locked=True),
    ).all()
    ids = conn.scalars(
        select(AuthenticationSession.id)
        .where(
            AuthenticationSession.user_id.in_(users),
            AuthenticationSession.id.in_([row.id for row in candidates]),
            AuthenticationSession.absolute_expires_at <= now,
        )
        .order_by(AuthenticationSession.id)
        .with_for_update(skip_locked=True),
    ).all()
    if not ids:
        return 0
    conn.execute(
        select(RefreshToken.token_digest)
        .where(RefreshToken.session_id.in_(ids))
        .order_by(RefreshToken.session_id, RefreshToken.token_digest)
        .with_for_update()
    ).all()
    return conn.execute(
        delete(AuthenticationSession).where(
            AuthenticationSession.id.in_(ids),
            AuthenticationSession.absolute_expires_at <= now,
        )
    ).rowcount


def _rate_batch(conn: Connection, now: datetime, size: int) -> int:
    eligible = (
        LoginRateState.cleanup_after <= now,
        or_(
            LoginRateState.blocked_until.is_(None), LoginRateState.blocked_until <= now
        ),
        ~select(LoginRateEvent.id)
        .where(
            LoginRateEvent.scope == LoginRateState.scope,
            LoginRateEvent.key_digest == LoginRateState.key_digest,
            LoginRateEvent.occurred_at > now - timedelta(minutes=15),
        )
        .exists(),
    )
    keys = conn.execute(
        select(LoginRateState.scope, LoginRateState.key_digest)
        .where(*eligible)
        .order_by(LoginRateState.scope, LoginRateState.key_digest)
        .limit(size)
        .with_for_update(skip_locked=True),
    ).all()
    if not keys:
        return 0
    return conn.execute(
        delete(LoginRateState).where(
            tuple_(LoginRateState.scope, LoginRateState.key_digest).in_(
                [tuple(key) for key in keys]
            ),
            *eligible,
        )
    ).rowcount


def cleanup(
    engine: Engine, now: datetime, *, batch_size: int = _BATCH_SIZE
) -> tuple[int, int, int]:
    if batch_size < 1 or now.utcoffset() is None:
        raise ValueError("Invalid cleanup settings")
    totals = []
    for batch in (_audit_batch, _session_batch, _rate_batch):
        total = 0
        while True:
            with engine.begin() as conn:
                changed = batch(conn, now, batch_size)
            if changed == 0:
                break
            total += changed
        totals.append(total)
    return tuple(totals)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args in (["-h"], ["--help"]):
        print(_USAGE)
        return 0
    if args != ["cleanup"]:
        print(_USAGE, file=sys.stderr)
        return 2
    try:
        engine = create_database_engine(load_database_url())
        try:
            audit, sessions, rate_states = cleanup(engine, utc_now())
        finally:
            engine.dispose()
    except (DatabaseConfigurationError, SQLAlchemyError, ValueError):
        print("Authentication cleanup could not be confirmed.", file=sys.stderr)
        return 1
    print(
        f"Cleanup complete. Audit records: {audit}; sessions: {sessions}; rate states: {rate_states}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
