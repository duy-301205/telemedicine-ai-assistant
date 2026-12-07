from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException

from app.db.auth_models import AuditLog
from app.db.consultation_models import (
    ConfirmedReportCurrent,
    ConfirmedReportVersion,
    ConsultationFeatureMutationReceipt,
    DoctorReportDraft,
)
from app.modules.consultations.schemas import ConfirmWrite, DoctorContent, DraftWrite
from app.modules.reports import service as ai_reports
from tests.test_consultation_models import apply_consultation
from tests.test_medical_record_schema import insert_user
from tests.test_report_contract import _request
from tests.test_report_models import apply_report
from tests.test_report_sources import _xray
from tests.test_report_transactions import (
    _request_body,
    auth_clock,
    auth_config,
    auth_db_engine,
    auth_env,
    auth_schema,
    medical_schema,
    report_case,
    xray_schema,
)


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
        apply_consultation(connection)
    return xray_schema


__all__ = [
    "auth_clock",
    "auth_config",
    "auth_db_engine",
    "auth_env",
    "auth_schema",
    "medical_schema",
    "xray_schema",
    "report_db",
    "report_case",
]


def _origin_request(method, auth_config):
    from fastapi import FastAPI
    from starlette.requests import Request

    app = FastAPI()
    app.state.auth_config = auth_config
    return Request(
        {
            "type": "http",
            "method": method,
            "app": app,
            "headers": [
                (b"origin", auth_config.origin.encode("ascii")),
                (b"x-csrf-protection", b"1"),
            ],
        }
    )


def _ai_report(auth, case):
    detail, _ = ai_reports.generate(auth, case, _request_body(ai_reports, auth, case))
    return detail.report.id, detail.report.statements


def _content(statements, replacement="Đã được bác sĩ rà soát."):
    return DoctorContent(
        edits=[{"statementId": statements[0].id, "replacement": replacement}],
        notes="Bác sĩ đã rà soát.",
    )


def test_draft_save_revision_idempotency_and_confirmed_snapshot(
    report_db, report_case, auth_config
):
    from app.modules.consultations import report_service as service

    case, _, auth = report_case
    ai_id, statements = _ai_report(auth, case)
    payload = DraftWrite(expectedRevision=0, content=_content(statements))
    draft = service.save_draft(
        auth, case, ai_id, payload, _origin_request("PUT", auth_config), "save-1"
    )
    assert draft.revision == 1
    assert (
        service.save_draft(
            auth, case, ai_id, payload, _origin_request("PUT", auth_config), "save-1"
        )
        == draft
    )
    with pytest.raises(HTTPException, match="IDEMPOTENCY_KEY_CONFLICT"):
        service.save_draft(
            auth,
            case,
            ai_id,
            DraftWrite(
                expectedRevision=0, content=DoctorContent(edits=[], notes="Khác.")
            ),
            _origin_request("PUT", auth_config),
            "save-1",
        )
    with pytest.raises(HTTPException, match="DOCTOR_DRAFT_CHANGED"):
        service.save_draft(
            auth, case, ai_id, payload, _origin_request("PUT", auth_config), "save-2"
        )

    confirmed = service.confirm(
        auth,
        case,
        ai_id,
        ConfirmWrite(expectedDraftRevision=1, expectedCurrentConfirmedReportId=None),
        _origin_request("POST", auth_config),
        "confirm-1",
    )
    confirmed_replay = service.confirm(
        auth,
        case,
        ai_id,
        ConfirmWrite(expectedDraftRevision=1, expectedCurrentConfirmedReportId=None),
        _origin_request("POST", auth_config),
        "confirm-1",
    )
    assert confirmed_replay.summary.id == confirmed.summary.id
    assert confirmed.summary.version == 1
    assert confirmed.statements[0].origin == "DOCTOR_AUTHORED"
    updated = service.save_draft(
        auth,
        case,
        ai_id,
        DraftWrite(expectedRevision=1, content=_content(statements, "Later draft.")),
        _origin_request("PUT", auth_config),
        "save-2",
    )
    assert updated.revision == 2
    assert (
        service.get_confirmed(auth, case, confirmed.summary.id).statements[0].text
        == "Đã được bác sĩ rà soát."
    )
    assert (
        service.confirm(
            auth,
            case,
            ai_id,
            ConfirmWrite(
                expectedDraftRevision=2,
                expectedCurrentConfirmedReportId=confirmed.summary.id,
            ),
            _origin_request("POST", auth_config),
            "confirm-2",
        ).summary.version
        == 2
    )
    with report_db.connect() as connection:
        assert (
            connection.scalar(select(func.count()).select_from(DoctorReportDraft)) == 1
        )
        assert (
            connection.scalar(select(func.count()).select_from(ConfirmedReportVersion))
            == 2
        )
        assert (
            connection.scalar(
                select(func.count()).select_from(ConsultationFeatureMutationReceipt)
            )
            == 4
        )
        actions = AuditLog.__table__.c.action.in_(
            ["DOCTOR_REPORT_DRAFT_SAVED", "DOCTOR_REPORT_CONFIRMED"]
        )
        assert (
            connection.scalar(select(func.count()).select_from(AuditLog).where(actions))
            == 4
        )


def test_stale_source_blocks_confirm_and_history_cursor_is_exclusive(
    report_db, report_case, auth_config
):
    from app.modules.consultations import report_service as service

    case, owner, auth = report_case
    ai_id, statements = _ai_report(auth, case)
    draft = service.save_draft(
        auth,
        case,
        ai_id,
        DraftWrite(expectedRevision=0, content=_content(statements)),
        _origin_request("PUT", auth_config),
        "save-1",
    )
    with report_db.begin() as connection:
        _xray(connection, case, owner, "valid")
    workspace = service.workspace(auth, case, selected_ai_report_id=ai_id)
    assert workspace.selectedSource.stale and not workspace.selectedSource.canConfirm
    with pytest.raises(HTTPException, match="DOCTOR_REPORT_SOURCE_STALE"):
        service.confirm(
            auth,
            case,
            ai_id,
            ConfirmWrite(
                expectedDraftRevision=draft.revision,
                expectedCurrentConfirmedReportId=None,
            ),
            _origin_request("POST", auth_config),
            "confirm-stale",
        )
    new_ai, new_statements = _ai_report(auth, case)
    next_draft = service.save_draft(
        auth,
        case,
        new_ai,
        DraftWrite(expectedRevision=0, content=_content(new_statements)),
        _origin_request("PUT", auth_config),
        "save-next",
    )
    confirmed = service.confirm(
        auth,
        case,
        new_ai,
        ConfirmWrite(
            expectedDraftRevision=next_draft.revision,
            expectedCurrentConfirmedReportId=None,
        ),
        _origin_request("POST", auth_config),
        "confirm-next",
    )
    with report_db.begin() as connection:
        from app.db.xray_models import XrayImage

        connection.execute(
            XrayImage.__table__.update()
            .where(XrayImage.__table__.c.case_id == case)
            .values(stored_sha256="c" * 64)
        )
    assert service.get_confirmed(auth, case, confirmed.summary.id).summary.source.stale
    with pytest.raises(HTTPException, match="DOCTOR_REPORT_SOURCE_STALE"):
        service.confirm(
            auth,
            case,
            new_ai,
            ConfirmWrite(
                expectedDraftRevision=next_draft.revision,
                expectedCurrentConfirmedReportId=confirmed.summary.id,
            ),
            _origin_request("POST", auth_config),
            "confirm-after-stale",
        )
    with report_db.begin() as connection:
        connection.execute(
            XrayImage.__table__.update()
            .where(XrayImage.__table__.c.case_id == case)
            .values(stored_sha256="d" * 64)
        )
    latest_ai, latest_statements = _ai_report(auth, case)
    latest_draft = service.save_draft(
        auth,
        case,
        latest_ai,
        DraftWrite(expectedRevision=0, content=_content(latest_statements)),
        _origin_request("PUT", auth_config),
        "save-latest",
    )
    service.confirm(
        auth,
        case,
        latest_ai,
        ConfirmWrite(
            expectedDraftRevision=latest_draft.revision,
            expectedCurrentConfirmedReportId=confirmed.summary.id,
        ),
        _origin_request("POST", auth_config),
        "confirm-latest",
    )
    page = service.history(auth, case, before_version=None, limit=1)
    assert page.nextBeforeVersion == 2
    assert [item.version for item in page.items] == [2]
    assert [
        item.version
        for item in service.history(auth, case, before_version=2, limit=1).items
    ] == [1]


def test_lost_commit_ack_replays_the_receipt(report_db, report_case, auth_config):
    from app.modules.consultations import report_service as service

    case, _, auth = report_case
    ai_id, statements = _ai_report(auth, case)
    payload = DraftWrite(expectedRevision=0, content=_content(statements))

    @event.listens_for(report_db, "commit")
    def lose_ack(connection):
        receipt_count = connection.scalar(
            select(func.count()).select_from(ConsultationFeatureMutationReceipt)
        )
        if receipt_count:
            connection.connection.driver_connection.commit()
            raise OperationalError(None, None, RuntimeError("synthetic lost ACK"))

    try:
        with pytest.raises(HTTPException, match="SERVICE_UNAVAILABLE"):
            service.save_draft(
                auth,
                case,
                ai_id,
                payload,
                _origin_request("PUT", auth_config),
                "lost-ack",
            )
    finally:
        event.remove(report_db, "commit", lose_ack)

    replay = service.save_draft(
        auth, case, ai_id, payload, _origin_request("PUT", auth_config), "lost-ack"
    )
    assert replay.revision == 1
    with report_db.connect() as connection:
        assert (
            connection.scalar(select(func.count()).select_from(DoctorReportDraft)) == 1
        )
        assert (
            connection.scalar(
                select(func.count()).select_from(ConsultationFeatureMutationReceipt)
            )
            == 1
        )


def test_cross_case_and_role_boundaries(
    report_db, report_case, auth_config, auth_clock
):
    from app.db.medical_record_models import MedicalCaseMember
    from app.modules.consultations import report_service as service

    case, owner, auth = report_case
    ai_id, statements = _ai_report(auth, case)
    draft = service.save_draft(
        auth,
        case,
        ai_id,
        DraftWrite(expectedRevision=0, content=_content(statements)),
        _origin_request("PUT", auth_config),
        "save-1",
    )
    confirmed = service.confirm(
        auth,
        case,
        ai_id,
        ConfirmWrite(expectedDraftRevision=1, expectedCurrentConfirmedReportId=None),
        _origin_request("POST", auth_config),
        "confirm-1",
    )
    with report_db.begin() as connection:
        colleague = insert_user(connection, role="DOCTOR")
        staff = insert_user(connection, role="STAFF")
        admin = insert_user(connection, role="ADMIN")
        other_case = __import__(
            "tests.test_medical_record_schema", fromlist=["insert_case"]
        ).insert_case(connection, owner=owner)
        connection.execute(
            MedicalCaseMember.__table__.insert().values(
                case_id=case,
                user_id=colleague,
                granted_by_user_id=owner,
                granted_at=auth_clock(),
            )
        )
        connection.execute(
            MedicalCaseMember.__table__.insert().values(
                case_id=case,
                user_id=staff,
                granted_by_user_id=owner,
                granted_at=auth_clock(),
            )
        )
    colleague_auth = _request(report_db, auth_config, auth_clock, colleague)
    staff_auth = _request(report_db, auth_config, auth_clock, staff)
    admin_auth = _request(report_db, auth_config, auth_clock, admin)
    assert service.workspace(colleague_auth, case).ownDraft is None
    other_doctor_draft = service.save_draft(
        colleague_auth,
        case,
        ai_id,
        DraftWrite(expectedRevision=0, content=_content(statements, "Separate draft.")),
        _origin_request("PUT", auth_config),
        "colleague-draft",
    )
    assert other_doctor_draft.id != draft.id
    assert service.workspace(staff_auth, case).ownDraft is None
    with pytest.raises(HTTPException, match="ACCESS_DENIED"):
        service.save_draft(
            staff_auth,
            case,
            ai_id,
            DraftWrite(expectedRevision=0, content=_content(statements)),
            _origin_request("PUT", auth_config),
            "staff",
        )
    with pytest.raises(HTTPException, match="NOT_FOUND"):
        service.get_confirmed(auth, other_case, confirmed.summary.id)
    with pytest.raises(HTTPException, match="NOT_FOUND"):
        service.workspace(admin_auth, case)
    assert draft.revision == 1


def test_two_connections_confirm_same_current_pointer_once(
    report_db, report_case, auth_config
):
    from app.modules.consultations import report_service as service

    case, owner, auth = report_case
    ai_id, statements = _ai_report(auth, case)
    draft = service.save_draft(
        auth,
        case,
        ai_id,
        DraftWrite(expectedRevision=0, content=_content(statements)),
        _origin_request("PUT", auth_config),
        "save-1",
    )
    auth2 = _request(report_db, auth_config, auth.service.clock, owner)
    barrier = Barrier(2, timeout=12)

    def confirm(session, key):
        barrier.wait()
        try:
            result = service.confirm(
                session,
                case,
                ai_id,
                ConfirmWrite(
                    expectedDraftRevision=draft.revision,
                    expectedCurrentConfirmedReportId=None,
                ),
                _origin_request("POST", auth_config),
                key,
            )
            return result.summary.id, None
        except HTTPException as error:
            return None, error.detail

    with ThreadPoolExecutor(2) as pool:
        outcomes = list(
            pool.map(
                lambda pair: confirm(*pair), [(auth, "confirm-a"), (auth2, "confirm-b")]
            )
        )
    assert sum(resource_id is not None for resource_id, _ in outcomes) == 1
    assert sorted(code for _, code in outcomes if code is not None) == [
        "CONFIRMED_CURRENT_CHANGED"
    ]
    with report_db.connect() as connection:
        assert (
            connection.scalar(select(func.count()).select_from(ConfirmedReportVersion))
            == 1
        )
        assert connection.scalar(
            select(ConfirmedReportCurrent.confirmed_report_id)
        ) == next(
            resource_id for resource_id, code in outcomes if resource_id is not None
        )
