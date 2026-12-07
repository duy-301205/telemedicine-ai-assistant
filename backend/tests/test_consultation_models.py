from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema, DropSchema

from app.db.auth_models import AuditLog
from app.db.consultation_models import (
    ConfirmedReportCurrent,
    ConfirmedReportVersion,
    Consultation,
    ConsultationFeatureMutationReceipt,
    ConsultationMeeting,
    ConsultationOutcome,
    DoctorReportDraft,
)
from app.db.report_models import ReportVersion
from app.modules.audit.service import (
    ACTIONS,
    CONSULTATION_ACTIONS,
    AuditWriteError,
    write_audit,
)
from tests.test_medical_record_schema import insert_case, insert_user
from tests.test_report_models import apply_report, report_values
from tests.test_xray_models import auth_schema, medical_schema, xray_schema

__all__ = ["auth_schema", "medical_schema", "xray_schema"]


@pytest.fixture
def auth_db_engine(test_database_url):
    """Give the ARM64-emulated DDL cleanup a bounded but workable timeout."""
    url = make_url(test_database_url)
    schema = f"consultation_test_{uuid4().hex}"
    options = "-c statement_timeout=30000"
    admin_engine = create_engine(
        url,
        poolclass=NullPool,
        connect_args={"connect_timeout": 2, "options": options},
        hide_parameters=True,
    )
    engine = create_engine(
        url,
        poolclass=NullPool,
        connect_args={
            "connect_timeout": 2,
            "options": f"-c search_path={schema} -c statement_timeout=30000",
        },
        hide_parameters=True,
    )
    try:
        with admin_engine.begin() as connection:
            connection.execute(CreateSchema(schema))
        try:
            yield engine
        finally:
            engine.dispose()
            with admin_engine.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
    finally:
        admin_engine.dispose()


def apply_audit(connection, *, downgrade=False):
    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[1] / "migrations")
    )
    revision = ScriptDirectory.from_config(config).get_revision("0006_report_audit")
    assert revision.down_revision == "0005_report_generation"
    with Operations.context(MigrationContext.configure(connection)):
        (revision.module.downgrade if downgrade else revision.module.upgrade)()


def apply_consultation(connection, *, downgrade=False):
    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[1] / "migrations")
    )
    revision = ScriptDirectory.from_config(config).get_revision(
        "0007_doctor_report_consultation"
    )
    assert revision.down_revision == "0006_report_audit"
    with Operations.context(MigrationContext.configure(connection)):
        (revision.module.downgrade if downgrade else revision.module.upgrade)()


@pytest.fixture
def consultation_schema(xray_schema):
    with xray_schema.begin() as connection:
        apply_report(connection)
        apply_audit(connection)
        apply_consultation(connection)
    return xray_schema


def insert_confirmable_report(connection, case_id, doctor_id):
    report = report_values(case_id, doctor_id)
    connection.execute(ReportVersion.__table__.insert().values(**report))
    return report["id"]


def consultation_values(case_id, doctor_id, report_id, *, state="PREPARING"):
    now = datetime.now(UTC)
    started = now if state in {"IN_PROGRESS", "COMPLETED"} else None
    completed = now + timedelta(seconds=1) if state == "COMPLETED" else None
    return {
        "id": uuid4(),
        "case_id": case_id,
        "sequence": 1,
        "host_doctor_id": doctor_id,
        "confirmed_report_id": report_id,
        "revision": 1,
        "state": state,
        "created_at": now,
        "started_at": started,
        "completed_at": completed,
    }


def insert_draft(connection, case_id, report_id, doctor_id):
    draft_id = uuid4()
    values = {
        "id": draft_id,
        "case_id": case_id,
        "ai_report_id": report_id,
        "owner_user_id": doctor_id,
        "revision": 1,
        "schema_version": 1,
        "working_content": {"edits": [], "notes": None},
        "created_at": datetime.now(UTC),
        "updated_at": datetime.now(UTC),
    }
    connection.execute(DoctorReportDraft.__table__.insert().values(**values))
    return values


def insert_confirmed(connection, draft, *, version=1):
    values = {
        "id": uuid4(),
        "case_id": draft["case_id"],
        "version": version,
        "ai_report_id": draft["ai_report_id"],
        "draft_id": draft["id"],
        "draft_revision": draft["revision"],
        "confirmed_by": draft["owner_user_id"],
        "confirmed_at": datetime.now(UTC),
        "schema_version": 1,
        "content_snapshot": draft["working_content"],
    }
    connection.execute(ConfirmedReportVersion.__table__.insert().values(**values))
    return values


def test_upgrade_from_0006_empty_downgrade_and_reupgrade_preserve_prior_data(
    xray_schema,
):
    with xray_schema.begin() as connection:
        apply_report(connection)
        owner = insert_user(connection)
        case_id = insert_case(connection, owner=owner)
        report_id = insert_confirmable_report(connection, case_id, owner)
        apply_audit(connection)
        audit_id = uuid4()
        connection.execute(
            AuditLog.__table__.insert().values(
                id=audit_id,
                actor_user_id=owner,
                actor_kind="USER",
                action="REPORT_GENERATE",
                occurred_at=datetime.now(UTC),
                outcome="SUCCESS",
                case_id=case_id,
                report_version_id=report_id,
            )
        )
        before = set(inspect(connection).get_table_names())
        apply_consultation(connection)
        expected_tables = {
            "doctor_report_drafts",
            "confirmed_report_versions",
            "confirmed_report_current",
            "consultations",
            "consultation_meetings",
            "consultation_outcomes",
            "consultation_feature_mutation_receipts",
        }
        assert expected_tables <= set(inspect(connection).get_table_names())
        assert (
            connection.scalar(
                select(AuditLog.__table__.c.report_version_id).where(
                    AuditLog.__table__.c.id == audit_id
                )
            )
            == report_id
        )

        apply_consultation(connection, downgrade=True)
        assert set(inspect(connection).get_table_names()) == before
        assert (
            connection.scalar(
                select(ReportVersion.__table__.c.id).where(
                    ReportVersion.__table__.c.id == report_id
                )
            )
            == report_id
        )

        apply_consultation(connection)
        assert expected_tables <= set(inspect(connection).get_table_names())


def test_draft_and_confirmed_report_identity_and_immutability(consultation_schema):
    with consultation_schema.begin() as connection:
        owner = insert_user(connection)
        other_owner = insert_user(connection)
        case_id = insert_case(connection, owner=owner)
        other_case = insert_case(connection, owner=owner)
        report_id = insert_confirmable_report(connection, case_id, owner)
        other_report_id = insert_confirmable_report(connection, other_case, owner)
        draft = insert_draft(connection, case_id, report_id, owner)
        confirmed = insert_confirmed(connection, draft)

        # Editing a draft after confirmation must not invalidate the immutable
        # historical snapshot captured at its prior revision.
        connection.execute(
            DoctorReportDraft.__table__.update()
            .where(DoctorReportDraft.__table__.c.id == draft["id"])
            .values(revision=2, updated_at=datetime.now(UTC))
        )
        assert (
            connection.scalar(
                select(ConfirmedReportVersion.__table__.c.draft_revision).where(
                    ConfirmedReportVersion.__table__.c.id == confirmed["id"]
                )
            )
            == 1
        )

        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(
                DoctorReportDraft.__table__.insert().values(
                    **(draft | {"id": uuid4(), "owner_user_id": owner})
                )
            )
        for invalid in (
            {"case_id": other_case},
            {"ai_report_id": other_report_id},
            {"revision": 0},
            {"schema_version": 0},
            {"working_content": []},
        ):
            with pytest.raises(IntegrityError), connection.begin_nested():
                candidate = draft | {"id": uuid4()}
                connection.execute(
                    DoctorReportDraft.__table__.insert().values(**(candidate | invalid))
                )

        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(
                ConfirmedReportVersion.__table__.insert().values(
                    **(
                        confirmed
                        | {
                            "id": uuid4(),
                            "version": 2,
                            "draft_revision": 2,
                            "confirmed_by": other_owner,
                        }
                    )
                )
            )

        current = ConfirmedReportCurrent.__table__
        connection.execute(
            current.insert().values(
                case_id=case_id, confirmed_report_id=confirmed["id"]
            )
        )
        for invalid in (
            {"case_id": other_case, "confirmed_report_id": confirmed["id"]},
            {"case_id": case_id, "confirmed_report_id": uuid4()},
        ):
            with pytest.raises(IntegrityError), connection.begin_nested():
                connection.execute(current.insert().values(**invalid))

        for statement in (
            ConfirmedReportVersion.__table__.update().values(version=2),
            ConfirmedReportVersion.__table__.delete(),
        ):
            with (
                pytest.raises(IntegrityError, match="immutable"),
                connection.begin_nested(),
            ):
                connection.execute(
                    statement.where(
                        ConfirmedReportVersion.__table__.c.id == confirmed["id"]
                    )
                )


def test_consultation_lifecycle_partial_unique_and_related_resources(
    consultation_schema,
):
    with consultation_schema.begin() as connection:
        owner = insert_user(connection)
        case_id = insert_case(connection, owner=owner)
        report_id = insert_confirmable_report(connection, case_id, owner)
        draft = insert_draft(connection, case_id, report_id, owner)
        confirmed = insert_confirmed(connection, draft)
        first = consultation_values(case_id, owner, confirmed["id"])
        consultations = Consultation.__table__
        connection.execute(consultations.insert().values(**first))

        for invalid in (
            {"state": "INVALID"},
            {"sequence": 0},
            {"revision": 0},
            {"confirmed_report_id": uuid4()},
            {"case_id": uuid4()},
            {"started_at": datetime.now(UTC)},
        ):
            with pytest.raises(IntegrityError), connection.begin_nested():
                connection.execute(
                    consultations.insert().values(**(first | {"id": uuid4()} | invalid))
                )

        second = first | {"id": uuid4(), "sequence": 2}
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(consultations.insert().values(**second))

        connection.execute(
            consultations.update()
            .where(consultations.c.id == first["id"])
            .values(
                state="IN_PROGRESS",
                revision=2,
                started_at=datetime.now(UTC),
            )
        )
        connection.execute(
            consultations.update()
            .where(consultations.c.id == first["id"])
            .values(
                state="COMPLETED",
                revision=3,
                completed_at=datetime.now(UTC) + timedelta(seconds=1),
            )
        )
        connection.execute(consultations.insert().values(**second))

        meeting = {
            "case_id": case_id,
            "consultation_id": first["id"],
            "provider": "ZOOM",
            "meeting_key": "internal-room_1",
            "provider_meeting_number": "123456789",
            "provider_account_id": "acct-1",
            "provider_host_user_id": "host-1",
            "binding_revision": 1,
            "observation": "UNKNOWN",
            "observed_at": None,
        }
        connection.execute(ConsultationMeeting.__table__.insert().values(**meeting))
        for invalid in (
            {"case_id": uuid4()},
            {"provider": "OTHER"},
            {"meeting_key": "contains spaces"},
            {"provider_meeting_number": "bad-number"},
            {"binding_revision": 0},
            {"observation": "ACTIVE"},
        ):
            with pytest.raises(IntegrityError), connection.begin_nested():
                connection.execute(
                    ConsultationMeeting.__table__.insert().values(**(meeting | invalid))
                )

        outcome = {
            "case_id": case_id,
            "consultation_id": first["id"],
            "notes": "Synthetic note",
            "result": None,
            "saved_by": owner,
            "saved_at": datetime.now(UTC),
        }
        connection.execute(ConsultationOutcome.__table__.insert().values(**outcome))
        receipt = {
            "actor_user_id": owner,
            "case_id": case_id,
            "operation": "SAVE_DRAFT",
            "target_key": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "request_digest": "a" * 64,
            "resource_id": first["id"],
            "committed_revision": 2,
            "status_code": 200,
            "created_at": datetime.now(UTC),
        }
        connection.execute(
            ConsultationFeatureMutationReceipt.__table__.insert().values(**receipt)
        )
        assert not (ACTIONS & CONSULTATION_ACTIONS)
        audit_id = write_audit(
            connection,
            action="CONSULTATION_CREATED",
            outcome="SUCCESS",
            occurred_at=datetime.now(UTC),
            actor_user_id=owner,
            case_id=case_id,
        )
        assert (
            connection.scalar(
                select(AuditLog.__table__.c.case_id).where(
                    AuditLog.__table__.c.id == audit_id
                )
            )
            == case_id
        )
        with pytest.raises(AuditWriteError):
            write_audit(
                connection,
                action="CONSULTATION_CREATED",
                outcome="SUCCESS",
                occurred_at=datetime.now(UTC),
                actor_user_id=owner,
            )


def test_downgrade_refuses_to_discard_any_feature_data(consultation_schema):
    with consultation_schema.begin() as connection:
        owner = insert_user(connection)
        case_id = insert_case(connection, owner=owner)
        report_id = insert_confirmable_report(connection, case_id, owner)
        draft = insert_draft(connection, case_id, report_id, owner)
        insert_confirmed(connection, draft)
        with (
            pytest.raises(
                DBAPIError, match="Downgrade would discard consultation data"
            ),
            connection.begin_nested(),
        ):
            apply_consultation(connection, downgrade=True)
