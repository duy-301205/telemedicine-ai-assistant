from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from threading import Event
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from app.db.auth_models import AuditLog
from app.db.medical_record_models import MedicalCaseMember
from app.db.xray_models import XrayAnalysis
from app.modules.audit.service import AuditWriteError
from app.modules.xray import analysis
from app.modules.xray.provider import (
    InvalidXrayFixtureError,
    InvalidXrayInputError,
    MockXrayProvider,
    XrayProviderUnavailableError,
)
from app.modules.xray.storage import XrayStorage
from tests.auth_fixtures import expect
from tests.test_medical_cases import _create
from tests.test_xray_analysis_api import _FIXTURES_DIR
from tests.test_xray_images_api import (
    auth_clock,
    auth_config,
    auth_db_engine,
    auth_env,
    auth_production_http,
    auth_schema,
    error,
    image_id,
    medical_schema,
    scenario,
    setup,
    write,
    xray,
)

__all__ = [
    "auth_clock",
    "auth_config",
    "auth_db_engine",
    "auth_env",
    "auth_production_http",
    "auth_schema",
    "medical_schema",
    "scenario",
    "setup",
    "xray",
]

_TABLE = XrayAnalysis.__table__


def _image(xray, *, staff=False):
    _, users, send, _ = xray
    case_id, case_path = _create(
        send, "staff" if staff else "owner", users["owner"] if staff else None
    )
    base = case_path + "/xray"
    image = image_id(
        write(
            send, base, data=(_FIXTURES_DIR / "synthetic_cxr_primary.png").read_bytes()
        )
    )
    return UUID(case_id), UUID(image), base + "/" + image


def _call(send, url, intent="run", actor="owner"):
    return send(actor, "POST", url + "/analysis", json={"intent": intent})


def _read(send, url):
    return expect(send("owner", "GET", url + "/analysis"), 200).json()


@pytest.mark.parametrize(
    ("failure", "status", "code", "retryable"),
    [
        (InvalidXrayFixtureError, 200, "INVALID_FIXTURE", False),
        (XrayProviderUnavailableError, 200, "PROCESSING_UNAVAILABLE", True),
        (InvalidXrayInputError, 503, "PROCESSING_UNAVAILABLE", True),
        (RuntimeError, 200, "PROCESSING_UNAVAILABLE", True),
    ],
)
def test_failure_policy_retry_and_audit(
    xray, monkeypatch, failure, status, code, retryable
):
    engine, _, send, _ = xray
    _, ident, url = _image(xray)

    def fail(*args):
        raise failure("synthetic failure")

    with monkeypatch.context() as patch:
        patch.setattr(MockXrayProvider, "analyze", fail)
        result = expect(_call(send, url), status)
    if status == 503:
        assert result.json()["code"] == "STORAGE_UNAVAILABLE"
    state = _read(send, url)
    assert state["status"] == "failed"
    assert state["imageId"] == str(ident)
    assert state["error"] == {"code": code, "retryable": retryable}
    assert "predictions" not in state
    error(write(send, url, 42, method="PUT"), 409, "REPLACE_NOT_ALLOWED")
    error(_call(send, url), 409, "ANALYSIS_RETRY_REQUIRED")
    if retryable:
        retried = expect(_call(send, url, "retry"), 200).json()
        assert retried["status"] == "succeeded"
        assert retried["imageId"] == str(ident)
    else:
        error(_call(send, url, "retry"), 409, "ANALYSIS_RETRY_NOT_ALLOWED")
    audit = AuditLog.__table__
    with engine.connect() as conn:
        actions = conn.execute(select(audit.c.action, audit.c.outcome)).all()
    assert ("XRAY_ANALYZE", "FAILURE") in actions
    assert ("XRAY_RETRY", "SUCCESS" if retryable else "FAILURE") in actions


def test_storage_integrity_failure_is_persisted(xray):
    _, _, send, root = xray
    _, ident, url = _image(xray)
    (root / f"{ident.hex}.png").write_bytes(b"synthetic corruption")
    error(_call(send, url), 503, "STORAGE_UNAVAILABLE")
    assert _read(send, url)["error"] == {
        "code": "PROCESSING_UNAVAILABLE",
        "retryable": True,
    }


@pytest.mark.parametrize("revoke", [False, True])
def test_active_attempt_latch_and_final_authorization(xray, monkeypatch, revoke):
    engine, users, send, _ = xray
    case_id, ident, url = _image(xray, staff=True)
    entered, release = Event(), Event()
    real = MockXrayProvider.analyze

    def hold(self, source):
        entered.set()
        assert release.wait(12)
        return real(self, source)

    monkeypatch.setattr(MockXrayProvider, "analyze", hold)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(_call, send, url, actor="staff")
        try:
            assert entered.wait(10)
            assert _read(send, url)["status"] == "in_progress"
            assert (
                expect(_call(send, url, "retry"), 200).json()["status"] == "in_progress"
            )
            error(write(send, url, 42, method="PUT"), 409, "REPLACE_NOT_ALLOWED")
            if revoke:
                members = MedicalCaseMember.__table__
                with engine.begin() as conn:
                    conn.execute(
                        members.delete().where(
                            members.c.case_id == case_id,
                            members.c.user_id == users["staff"],
                        )
                    )
        finally:
            release.set()
        response = future.result(timeout=15)
    if revoke:
        error(response, 404, "NOT_FOUND")
        assert _read(send, url)["error"] == {
            "code": "PROCESSING_INTERRUPTED",
            "retryable": True,
        }
        assert expect(_call(send, url, "retry"), 200).json()["imageId"] == str(ident)
    else:
        assert expect(response, 200).json()["status"] == "succeeded"


def test_unknown_finalize_commit_recovers_request_and_restart(xray, monkeypatch):
    engine, _, send, _ = xray
    _, ident, url = _image(xray)

    def lost(*args, **kwargs):
        raise SQLAlchemyError("synthetic finalization outage")

    with monkeypatch.context() as patch:
        patch.setattr(analysis, "_finalize", lost)
        error(_call(send, url), 503, "SERVICE_UNAVAILABLE")
    with engine.connect() as conn:
        assert (
            conn.scalar(select(_TABLE.c.status).where(_TABLE.c.image_id == ident))
            == "in_progress"
        )
    assert _read(send, url)["error"]["code"] == "PROCESSING_INTERRUPTED"
    _, restarted, restart_url = _image(xray)
    with monkeypatch.context() as patch:
        patch.setattr(analysis, "_finalize", lost)
        error(_call(send, restart_url), 503, "SERVICE_UNAVAILABLE")
    analysis.recover_startup(engine, lambda: datetime.now(UTC))
    with engine.connect() as conn:
        assert (
            conn.scalar(select(_TABLE.c.status).where(_TABLE.c.image_id == restarted))
            == "failed"
        )
    assert (
        expect(_call(send, restart_url, "retry"), 200).json()["status"] == "succeeded"
    )


def test_stale_finalize_does_not_overwrite_new_attempt(xray, monkeypatch):
    engine, _, send, _ = xray
    _, ident, url = _image(xray)
    newer = uuid4()
    real = analysis._finalize

    def superseded(*args, **kwargs):
        with engine.begin() as conn:
            conn.execute(
                update(_TABLE)
                .where(_TABLE.c.image_id == ident)
                .values(attempt_id=newer)
            )
        return real(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(analysis, "_finalize", superseded)
        assert expect(_call(send, url), 200).json()["status"] == "in_progress"
    with engine.connect() as conn:
        data = (
            conn.execute(select(_TABLE).where(_TABLE.c.image_id == ident))
            .mappings()
            .one()
        )
    assert data["attempt_id"] == newer and data["predictions"] is None
    assert expect(_call(send, url, "retry"), 200).json()["status"] == "succeeded"


def test_rejected_requests_leave_slot_replaceable(xray):
    _, _, send, _ = xray
    _, _, url = _image(xray)
    error(_call(send, url, actor="admin"), 404, "NOT_FOUND")
    error(_call(send, url, "invalid"), 422, "VALIDATION_ERROR")
    error(
        send(
            "owner",
            "POST",
            url + "/analysis",
            content=b"{}",
            headers={"content-type": "text/plain"},
        ),
        415,
        "UNSUPPORTED_MEDIA_TYPE",
    )
    error(_call(send, url, "retry"), 409, "ANALYSIS_RETRY_NOT_ALLOWED")
    assert _read(send, url)["status"] == "not_started"
    image_id(write(send, url, 42, method="PUT"), 200)


@pytest.mark.parametrize("phase", ["start", "finish"])
def test_commit_acknowledgment_lost_preserves_durable_state(xray, monkeypatch, phase):
    _, _, send, _ = xray
    _, _, url = _image(xray)
    real = analysis.authorized_xray_mutation
    real_run = analysis._run_provider
    count = 0
    provider_called = False

    @contextmanager
    def lose_ack(*args):
        nonlocal count
        count += 1
        with real(*args) as result:
            yield result
        if (phase, count) in {("start", 1), ("finish", 2)}:
            raise SQLAlchemyError("synthetic connection loss after commit")

    def mark_provider(*args):
        nonlocal provider_called
        provider_called = True
        return real_run(*args)

    with monkeypatch.context() as patch:
        patch.setattr(analysis, "authorized_xray_mutation", lose_ack)
        patch.setattr(analysis, "_run_provider", mark_provider)
        error(_call(send, url), 503, "SERVICE_UNAVAILABLE")
    assert provider_called is (phase == "finish")
    state = _read(send, url)
    if phase == "finish":
        assert state["status"] == "succeeded"
        assert expect(_call(send, url), 200).json() == state
    else:
        assert state["error"]["code"] == "PROCESSING_INTERRUPTED"
        assert expect(_call(send, url, "retry"), 200).json()["status"] == "succeeded"


def test_audit_start_failure_rolls_back_latch(xray, monkeypatch):
    _, _, send, _ = xray
    _, _, url = _image(xray)

    def fail(*args):
        raise AuditWriteError()

    with monkeypatch.context() as patch:
        patch.setattr(analysis, "_audit", fail)
        error(_call(send, url), 503, "SERVICE_UNAVAILABLE")
    assert _read(send, url)["status"] == "not_started"
    image_id(write(send, url, 42, method="PUT"), 200)


def test_invalid_provider_model_cannot_bypass_validation(xray, monkeypatch):
    _, _, send, _ = xray
    _, _, url = _image(xray)
    real = MockXrayProvider.analyze

    def invalid(self, source):
        result = real(self, source)
        result.predictions[0] = result.predictions[0].model_copy(
            update={"score": float("nan")}
        )
        return result

    monkeypatch.setattr(MockXrayProvider, "analyze", invalid)
    state = expect(_call(send, url), 200).json()
    assert state["error"] == {"code": "INVALID_FIXTURE", "retryable": False}
    assert "predictions" not in state


def test_replace_wins_under_case_lock(xray, monkeypatch):
    _, _, send, _ = xray
    _, _, url = _image(xray)
    started, release, analyze_entered = Event(), Event(), Event()
    real_publish, real_start = XrayStorage.publish, analysis._start

    def hold_publish(*args):
        started.set()
        assert release.wait(12)
        return real_publish(*args)

    def observe_start(*args):
        analyze_entered.set()
        return real_start(*args)

    monkeypatch.setattr(XrayStorage, "publish", hold_publish)
    monkeypatch.setattr(analysis, "_start", observe_start)
    with ThreadPoolExecutor(max_workers=2) as executor:
        replacement = executor.submit(write, send, url, 42, method="PUT")
        try:
            assert started.wait(10)
            request = executor.submit(_call, send, url)
            assert analyze_entered.wait(10)
        finally:
            release.set()
        current = image_id(replacement.result(timeout=10), 200)
        error(request.result(timeout=10), 404, "NOT_FOUND")
    base = url.rsplit("/", 1)[0]
    assert _read(send, base + "/" + current)["status"] == "not_started"
