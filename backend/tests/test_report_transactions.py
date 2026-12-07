from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import event, func, select
from starlette.exceptions import HTTPException

from app.db.auth_models import AuditLog
from app.db.medical_record_models import MedicalCaseMember
from app.db.report_models import ReportCurrent, ReportVersion
from app.modules.audit.service import AuditWriteError
from app.modules.reports.generator import DEFAULT_REPORT_GENERATOR
from app.modules.reports.schemas import GenerateRequest
from tests.test_medical_record_schema import insert_case, insert_user
from tests.test_report_contract import _request, auth_clock, auth_config, auth_env
from tests.test_report_models import apply_report
from tests.test_report_sources import _medical, _xray
from tests.test_xray_models import (
    auth_db_engine,
    auth_schema,
    medical_schema,
    xray_schema,
)

__all__ = [
    "auth_clock",
    "auth_config",
    "auth_env",
    "auth_db_engine",
    "auth_schema",
    "medical_schema",
    "xray_schema",
]


@pytest.fixture
def report_db(xray_schema):
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.script import ScriptDirectory

    config = Config()
    config.set_main_option("script_location", "migrations")
    scripts = ScriptDirectory.from_config(config)
    with xray_schema.begin() as connection:
        apply_report(connection)
        with Operations.context(MigrationContext.configure(connection)):
            scripts.get_revision("0006_report_audit").module.upgrade()
    return xray_schema


@pytest.fixture
def report_case(report_db, auth_config, auth_clock):
    with report_db.begin() as connection:
        owner = insert_user(connection)
        case = insert_case(connection, owner=owner)
        _medical(connection, case, "valid")
    return case, owner, _request(report_db, auth_config, auth_clock, owner)


def _request_body(service, auth, case):
    workspace = service.workspace(auth, case)
    return GenerateRequest(
        sourceToken=workspace.readiness.sourceToken,
        expectedCurrentReportId=workspace.current.id if workspace.current else None,
    )


class HookGenerator:
    identity = DEFAULT_REPORT_GENERATOR.identity

    def __init__(self, hook):
        self.hook = hook

    def generate(self, snapshot):
        self.hook()
        return DEFAULT_REPORT_GENERATOR.generate(snapshot)


def test_generate_replay_history_and_source_change(report_db, report_case):
    from app.modules.reports import service

    case, owner, auth = report_case
    request = _request_body(service, auth, case)
    first, created = service.generate(auth, case, request)
    assert created and first.report.version == 1
    replay, created = service.generate(auth, case, request)
    assert not created and replay.report.id == first.report.id
    with report_db.begin() as connection:
        _xray(connection, case, owner, "valid")
    assert service.get_version(auth, case, first.report.id).stale
    with pytest.raises(HTTPException, match="REPORT_SOURCE_CHANGED"):
        service.generate(auth, case, request)
    second, created = service.generate(auth, case, _request_body(service, auth, case))
    assert created and second.report.version == 2
    assert service.get_version(auth, case, first.report.id).report == first.report
    batch = service.history(auth, case, before_version=None, limit=1)
    assert [item.version for item in batch.items] == [2]
    assert batch.nextBeforeVersion == 2
    assert [
        item.version
        for item in service.history(auth, case, before_version=2, limit=1).items
    ] == [1]
    audit = AuditLog.__table__
    with report_db.connect() as connection:
        rows = connection.execute(
            select(
                audit.c.action,
                audit.c.case_id,
                audit.c.report_version_id,
                audit.c.actor_user_id,
            ).where(
                audit.c.outcome == "SUCCESS", audit.c.report_version_id.is_not(None)
            )
        ).all()
    assert ("REPORT_GENERATE", case, first.report.id, owner) in rows
    assert ("REPORT_REGENERATE", case, second.report.id, owner) in rows


def test_two_connections_publish_one_version(
    report_db, report_case, auth_config, auth_clock
):
    from app.modules.reports import service

    case, owner, auth = report_case
    other_session = _request(report_db, auth_config, auth_clock, owner)
    request = _request_body(service, auth, case)
    barrier = Barrier(2, timeout=12)
    generator = HookGenerator(barrier.wait)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(service.generate, auth, case, request, generator=generator)
        second = pool.submit(
            service.generate, other_session, case, request, generator=generator
        )
        a, b = first.result(timeout=20), second.result(timeout=20)
    assert a[0].report.id == b[0].report.id
    assert sorted([a[1], b[1]]) == [False, True]
    with report_db.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(ReportVersion)) == 1
        assert connection.scalar(select(ReportCurrent.report_id)) == a[0].report.id


def test_recheck_source_and_revocation(report_db, report_case, auth_config, auth_clock):
    from app.modules.reports import service

    case, owner, auth = report_case
    request = _request_body(service, auth, case)

    def add_source():
        with report_db.begin() as connection:
            _xray(connection, case, owner, "in_progress")

    with pytest.raises(HTTPException, match="REPORT_SOURCE_CHANGED"):
        service.generate(auth, case, request, generator=HookGenerator(add_source))
    members = MedicalCaseMember.__table__
    with report_db.begin() as connection:
        user = insert_user(connection)
        connection.execute(
            members.insert().values(
                case_id=case,
                user_id=user,
                granted_by_user_id=owner,
                granted_at=auth_clock(),
            )
        )
    member_auth = _request(report_db, auth_config, auth_clock, user)

    def revoke():
        with report_db.begin() as connection:
            connection.execute(members.delete().where(members.c.case_id == case))

    with pytest.raises(HTTPException, match="NOT_FOUND"):
        service.generate(
            member_auth,
            case,
            _request_body(service, member_auth, case),
            generator=HookGenerator(revoke),
        )
    assert service.workspace(auth, case).current is None


def test_audit_rollback_and_lost_ack_replay(report_db, report_case, monkeypatch):
    from app.modules.reports import service

    case, _, auth = report_case
    request = _request_body(service, auth, case)
    original = service.write_audit

    def reject_success(connection, **kwargs):
        if kwargs["outcome"] == "SUCCESS":
            raise AuditWriteError()
        return original(connection, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(service, "write_audit", reject_success)
        with pytest.raises(HTTPException, match="SERVICE_UNAVAILABLE"):
            service.generate(auth, case, request)
    assert service.workspace(auth, case).current is None
    from sqlalchemy.exc import OperationalError

    @event.listens_for(report_db, "commit")
    def lose_ack(connection):
        if connection.scalar(select(ReportCurrent.report_id)) is not None:
            connection.connection.driver_connection.commit()
            raise OperationalError(None, None, RuntimeError("synthetic lost ACK"))

    try:
        with pytest.raises(HTTPException, match="SERVICE_UNAVAILABLE"):
            service.generate(auth, case, request)
    finally:
        event.remove(report_db, "commit", lose_ack)
    committed = service.workspace(auth, case).current
    assert committed is not None
    result, created = service.generate(auth, case, request)
    assert not created and result.report.id == committed.id


@pytest.mark.parametrize("changed", ["extraction", "analysis", "replacement"])
def test_pending_source_changes_during_generation(
    report_db, auth_config, auth_clock, changed
):
    from app.db.medical_record_models import MedicalExtraction
    from app.db.xray_models import XrayAnalysis, XrayImage
    from app.modules.reports import service
    from tests.test_report_sources import GROUPS, NOW

    with report_db.begin() as connection:
        owner = insert_user(connection)
        case = insert_case(connection, owner=owner)
        document = _medical(
            connection, case, "not_processed" if changed == "extraction" else "valid"
        )
        image, _ = _xray(
            connection,
            case,
            owner,
            {
                "extraction": "valid",
                "analysis": "in_progress",
                "replacement": "not_processed",
            }[changed],
        )
    auth = _request(report_db, auth_config, auth_clock, owner)
    request = _request_body(service, auth, case)

    def finalize():
        with report_db.begin() as connection:
            if changed == "extraction":
                connection.execute(
                    MedicalExtraction.__table__.insert().values(
                        document_id=document,
                        source="mock",
                        status="succeeded",
                        groups={group: [] for group in GROUPS},
                        updated_at=NOW,
                    )
                )
            elif changed == "analysis":
                connection.execute(
                    XrayAnalysis.__table__.update()
                    .where(XrayAnalysis.image_id == image)
                    .values(status="no_fixture", finished_at=auth_clock())
                )
            else:
                connection.execute(
                    XrayImage.__table__.delete().where(XrayImage.id == image)
                )
                _xray(connection, case, owner, "not_processed")

    with pytest.raises(HTTPException, match="REPORT_SOURCE_CHANGED"):
        service.generate(auth, case, request, generator=HookGenerator(finalize))
    assert service.workspace(auth, case).current is None
    assert service.generate(auth, case, _request_body(service, auth, case))[1]


def test_failed_generator_preserves_current_and_historical_reselection(
    report_db, report_case
):
    from app.db.xray_models import XrayImage
    from app.modules.reports import service

    case, owner, auth = report_case
    original, _ = service.generate(auth, case, _request_body(service, auth, case))
    with report_db.begin() as connection:
        image, _ = _xray(connection, case, owner, "not_processed")

    def fail():
        raise ValueError("synthetic error")

    with pytest.raises(HTTPException, match="REPORT_UNAVAILABLE"):
        service.generate(
            auth,
            case,
            _request_body(service, auth, case),
            generator=HookGenerator(fail),
        )
    assert service.workspace(auth, case).current.id == original.report.id
    second, _ = service.generate(auth, case, _request_body(service, auth, case))
    assert second.report.version == 2
    with report_db.begin() as connection:
        connection.execute(XrayImage.__table__.delete().where(XrayImage.id == image))
    reused, created = service.generate(auth, case, _request_body(service, auth, case))
    assert not created and reused.report.id == original.report.id
    assert [
        item.version
        for item in service.history(auth, case, before_version=None, limit=20).items
    ] == [2, 1]


def test_changed_pointer_rejects_nonmatching_target(report_db, report_case):
    from app.modules.reports import service
    from app.modules.reports.generator import RuleBasedReportGenerator
    from app.modules.reports.sources import project_sources, source_readiness

    case, _, auth = report_case
    original = _request_body(service, auth, case)
    alternate = RuleBasedReportGenerator(generator_version="2")
    with report_db.connect() as connection:
        token = source_readiness(
            project_sources(connection, case), alternate.identity
        ).sourceToken

    def change_current():
        service.generate(
            auth,
            case,
            GenerateRequest(sourceToken=token, expectedCurrentReportId=None),
            generator=alternate,
        )

    with pytest.raises(HTTPException, match="REPORT_CURRENT_CHANGED"):
        service.generate(auth, case, original, generator=HookGenerator(change_current))
    assert service.workspace(auth, case).current.generator.version == "2"


def test_audit_downgrade_refuses_to_discard_report_event(report_db, report_case):
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.script import ScriptDirectory
    from sqlalchemy.exc import DBAPIError

    from app.modules.reports import service

    case, _, auth = report_case
    detail, _ = service.generate(auth, case, _request_body(service, auth, case))
    config = Config()
    config.set_main_option("script_location", "migrations")
    migration = (
        ScriptDirectory.from_config(config).get_revision("0006_report_audit").module
    )
    with report_db.begin() as connection:
        with (
            pytest.raises(
                DBAPIError, match="Downgrade would discard report audit data"
            ),
            connection.begin_nested(),
            Operations.context(MigrationContext.configure(connection)),
        ):
            migration.downgrade()
        assert (
            connection.scalar(
                select(AuditLog.report_version_id).where(
                    AuditLog.action == "REPORT_GENERATE"
                )
            )
            == detail.report.id
        )
