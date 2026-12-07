from datetime import UTC, datetime, timedelta
from secrets import token_bytes, token_hex
from uuid import uuid4

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError, OperationalError

from app.db.auth_models import AuthBase
from tests.auth_fixtures import auth_db_engine, auth_schema  # noqa: F401


def test_auth_schema_matches_all_traced_columns_and_indexes(request):
    engine = request.getfixturevalue("auth_schema")
    with engine.connect() as conn:
        inspector = inspect(conn)
        assert set(inspector.get_table_names()) == set(AuthBase.metadata.tables)
        # This fixture intentionally stops at 0002. Later audit columns are
        # exercised by the X-ray and report migration tests.
        later_audit_columns = {
            "case_id",
            "xray_image_id",
            "previous_xray_image_id",
            "report_version_id",
        }
        assert (
            sum(
                len(inspector.get_columns(name)) for name in inspector.get_table_names()
            )
            == 38
        )
        for name, table in AuthBase.metadata.tables.items():
            columns = inspector.get_columns(name)
            assert {c["name"]: c["nullable"] for c in columns} == {
                c.name: c.nullable
                for c in table.columns
                if name != "audit_logs" or c.name not in later_audit_columns
            }
            assert inspector.get_pk_constraint(name)["constrained_columns"] == [
                column.name for column in table.primary_key
            ]
            assert {idx.name for idx in table.indexes} <= {
                idx["name"] for idx in inspector.get_indexes(name)
            }
            assert {
                (tuple(fk.column_keys), fk.referred_table.name, fk.ondelete)
                for fk in table.foreign_key_constraints
            } == {
                (
                    tuple(fk["constrained_columns"]),
                    fk["referred_table"],
                    fk["options"].get("ondelete"),
                )
                for fk in inspector.get_foreign_keys(name)
            }
        assert conn.execute(text("SELECT id FROM admin_guard")).scalars().all() == [1]
        assert conn.scalar(text("SELECT count(*) FROM users")) == 0


def test_auth_constraints_cascade_and_guard_lock(request):
    engine = request.getfixturevalue("auth_schema")
    tables = AuthBase.metadata.tables
    user, session = uuid4(), uuid4()
    now = datetime.now(UTC)
    digest = token_bytes(32)
    with engine.begin() as conn:

        def reject(statement, **values):
            with pytest.raises(IntegrityError), conn.begin_nested():
                conn.execute(statement, values)

        user_insert = tables["users"].insert()
        user_values = dict(
            id=user,
            email="synthetic@example.com",
            display_name="Synthetic",
            password_hash=f"synthetic-hash-{token_hex(16)}",
            role="ADMIN",
            status="ACTIVE",
            must_change_password=True,
            created_at=now,
            updated_at=now,
        )
        reject(user_insert, **(user_values | {"role": "UNKNOWN"}))
        reject(user_insert, **(user_values | {"email": "UPPER@example.com"}))
        conn.execute(user_insert, user_values)
        reject(user_insert, **(user_values | {"id": uuid4()}))
        session_insert = tables["authentication_sessions"].insert()
        session_values = dict(
            id=session,
            user_id=user,
            created_at=now,
            last_activity_at=now,
            absolute_expires_at=now + timedelta(hours=8),
        )
        reject(session_insert, **(session_values | {"user_id": uuid4()}))
        reject(session_insert, **(session_values | {"revoked_at": now}))
        reject(
            session_insert,
            **(session_values | {"last_activity_at": now - timedelta(seconds=1)}),
        )
        conn.execute(session_insert, session_values)
        refresh = tables["refresh_tokens"].insert()
        reject(refresh, token_digest=b"x", session_id=session, issued_at=now)
        conn.execute(
            refresh, dict(token_digest=digest, session_id=session, issued_at=now)
        )
        reject(refresh, token_digest=token_bytes(32), session_id=session, issued_at=now)
        conn.execute(
            refresh,
            dict(
                token_digest=token_bytes(32),
                session_id=session,
                issued_at=now,
                consumed_at=now,
            ),
        )
        state = dict(scope="PAIR", key_digest=digest, cleanup_after=now)
        conn.execute(tables["login_rate_state"].insert(), state)
        reject(tables["login_rate_state"].insert(), **(state | {"scope": "OTHER"}))
        rate_event = tables["login_rate_events"].insert()
        reject(rate_event, scope="SOURCE", key_digest=digest, occurred_at=now)
        conn.execute(rate_event, dict(scope="PAIR", key_digest=digest, occurred_at=now))
        audit = tables["audit_logs"].insert()
        event = dict(
            id=uuid4(),
            actor_kind="OPERATOR",
            operator_ref="posix-euid:42",
            action="BOOTSTRAP",
            occurred_at=now,
            outcome="SUCCESS",
        )
        reject(audit, **(event | {"actor_kind": "SYSTEM"}))
        reject(audit, **(event | {"actor_user_id": user}))
        reject(audit, **(event | {"operator_ref": "unverified"}))
        conn.execute(audit, event)
        reject(tables["admin_guard"].insert(), id=2)
        conn.execute(
            text("DELETE FROM authentication_sessions WHERE id=:id"), {"id": session}
        )
        conn.execute(text("DELETE FROM login_rate_state"))
        assert conn.scalar(text("SELECT count(*) FROM refresh_tokens")) == 0
        assert conn.scalar(text("SELECT count(*) FROM login_rate_events")) == 0
        conn.execute(text("SELECT id FROM admin_guard WHERE id=1 FOR UPDATE"))
        with engine.begin() as other:
            with pytest.raises(OperationalError):
                other.execute(
                    text("SELECT id FROM admin_guard WHERE id=1 FOR UPDATE NOWAIT")
                )
            other.rollback()
