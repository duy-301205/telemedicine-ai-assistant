from datetime import UTC, datetime
from secrets import token_hex
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.modules.audit import service
from tests.auth_fixtures import secrets_absent

pytest_plugins = ("tests.auth_fixtures",)
NOW = datetime(2026, 1, 1, tzinfo=UTC)


def test_operator_identity_is_os_verified(monkeypatch):
    monkeypatch.setenv("OPERATOR_REF", "untrusted")
    value = service.resolve_operator_ref()
    if service.os.name == "nt":
        assert value is not None and value.startswith("windows-sid:S-")
    elif service.os.name == "posix":
        assert value == f"posix-euid:{service.os.geteuid()}"


@pytest.mark.parametrize("principal", [None, "posix-euid:123"])
def test_audit_insert_belongs_to_caller_transaction(
    auth_schema, monkeypatch, principal
):
    monkeypatch.setattr(service, "resolve_operator_ref", lambda: principal)
    with auth_schema.connect() as conn, auth_schema.connect() as observer:
        with pytest.raises(service.AuditWriteError):
            service.write_audit(
                conn, action="BOOTSTRAP", outcome="SUCCESS", occurred_at=NOW
            )
        txn = conn.begin()
        event = service.write_audit(
            conn,
            action="BOOTSTRAP",
            outcome="SUCCESS",
            actor_kind="OPERATOR",
            occurred_at=NOW,
        )
        query = text(
            "SELECT actor_kind, actor_user_id, operator_ref FROM audit_logs WHERE id=:id"
        )
        assert conn.execute(query, {"id": event}).one() == ("OPERATOR", None, principal)
        assert observer.execute(query, {"id": event}).first() is None
        txn.rollback()
        assert observer.execute(query, {"id": event}).first() is None


def test_success_persists_all_controlled_fields(auth_schema, auth_user):
    actor, _, _ = auth_user("ADMIN")
    target, _, _ = auth_user()
    with auth_schema.begin() as conn:
        event = service.write_audit(
            conn,
            action="ACCESS_DENIED",
            outcome="DENIED",
            occurred_at=NOW,
            actor_user_id=actor,
            target_user_id=target,
            reason_code="ACCESS_DENIED",
        )
    with auth_schema.connect() as conn:
        row = conn.execute(
            text("SELECT * FROM audit_logs WHERE id=:id"), {"id": event}
        ).one()
    assert row == (
        event,
        actor,
        target,
        "USER",
        None,
        "ACCESS_DENIED",
        NOW,
        "DENIED",
        "ACCESS_DENIED",
    )


@pytest.mark.parametrize("field", ["action", "outcome", "reason_code"])
def test_no_uncontrolled_values_in_audit_or_warning(auth_schema, caplog, field):
    marker = token_hex(16)
    fields = {
        "action": "LOGIN",
        "outcome": "FAILURE",
        "reason_code": "INVALID_CREDENTIALS",
    }
    fields[field] = marker
    with auth_schema.begin() as conn:
        with pytest.raises(service.AuditWriteError) as error:
            service.write_audit(conn, occurred_at=NOW, **fields)
        assert conn.scalar(text("SELECT count(*) FROM audit_logs")) == 0
    service.warn_audit_failure(action=marker)
    record = caplog.records[-1]
    assert record.audit_action == "UNKNOWN" and record.revocation_committed is False
    assert len(record.correlation_id) == 36 and record.exc_info is None
    secrets_absent((marker,), str(error.value), str(record.__dict__), caplog.text)


def test_failed_insert_savepoint_preserves_outer_transaction(auth_schema):
    with auth_schema.begin() as conn:
        with pytest.raises(service.AuditWriteError) as error, conn.begin_nested():
            service.write_audit(
                conn,
                action="USER_UPDATED",
                outcome="SUCCESS",
                occurred_at=NOW,
                target_user_id=uuid4(),
            )
        assert (
            error.value.__suppress_context__ and not error.value.connection_invalidated
        )
        service.write_audit(conn, action="LOGOUT", outcome="SUCCESS", occurred_at=NOW)
    with auth_schema.connect() as conn:
        assert conn.execute(text("SELECT action FROM audit_logs")).scalars().all() == [
            "LOGOUT"
        ]
