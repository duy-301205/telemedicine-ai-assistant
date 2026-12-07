from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from threading import Event
from uuid import uuid4

from PIL import Image
from sqlalchemy import select

from app.db.auth_models import AuditLog
from app.modules.xray import analysis, images
from app.modules.xray.provider import MockXrayProvider
from tests.auth_fixtures import expect
from tests.test_medical_cases import _create
from tests.test_xray_images_api import (
    auth_clock,
    auth_config,
    auth_db_engine,
    auth_env,
    auth_production_http,
    auth_schema,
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

_FIXTURES_DIR = (
    Path(__file__).resolve().parents[1] / "app" / "modules" / "xray" / "fixtures"
)


def _analysis_url(case_id: str, img_id: str) -> str:
    return f"/api/medical-record/cases/{case_id}/xray/{img_id}/analysis"


def test_read_and_process_analysis_contract_states(xray):
    _engine, _users, send, _root = xray
    case_id, _ = _create(send, "owner")
    primary_bytes = (_FIXTURES_DIR / "synthetic_cxr_primary.png").read_bytes()
    img_id = image_id(
        write(send, f"/api/medical-record/cases/{case_id}/xray", data=primary_bytes)
    )

    # 1. Initial GET returns not_started with no-store
    initial = expect(send("owner", "GET", _analysis_url(case_id, img_id)), 200)
    assert initial.headers.get("cache-control") == "no-store"
    assert initial.json() == {"imageId": img_id, "status": "not_started"}

    # 2. Retry from not_started -> 409
    expect(
        send("owner", "POST", _analysis_url(case_id, img_id), json={"intent": "retry"}),
        409,
    )

    # 3. Run from not_started -> succeeded with 3 predictions
    processed = expect(
        send("owner", "POST", _analysis_url(case_id, img_id), json={"intent": "run"}),
        200,
    )
    assert processed.headers.get("cache-control") == "no-store"
    body = processed.json()
    assert body["imageId"] == img_id
    assert body["status"] == "succeeded"
    assert body["provider"]["kind"] == "mock"
    assert len(body["predictions"]) == 3

    # 4. Subsequent GET and POST (both run & retry) reuse cached terminal result
    cached_get = expect(send("owner", "GET", _analysis_url(case_id, img_id)), 200)
    assert cached_get.json() == body
    cached_retry = expect(
        send("owner", "POST", _analysis_url(case_id, img_id), json={"intent": "retry"}),
        200,
    )
    assert cached_retry.json() == body


def test_process_analysis_no_fixture_and_authorization_matrix(xray):
    _engine, _users, send, _root = xray
    case_id, _ = _create(send, "owner")
    other_case_id, _ = _create(send, "owner")
    unmatched_bytes = (_FIXTURES_DIR / "synthetic_cxr_unmatched.png").read_bytes()
    img_id = image_id(
        write(
            send,
            f"/api/medical-record/cases/{case_id}/xray",
            data=unmatched_bytes,
        )
    )

    # ADMIN, outsider, stale ID and cross-case use the same 404.
    expect(send("admin", "GET", _analysis_url(case_id, img_id)), 404)
    expect(
        send("admin", "POST", _analysis_url(case_id, img_id), json={"intent": "run"}),
        404,
    )
    expect(send("doctor", "GET", _analysis_url(case_id, img_id)), 404)
    expect(send("owner", "GET", _analysis_url(other_case_id, img_id)), 404)
    expect(send("owner", "GET", _analysis_url(case_id, str(uuid4()))), 404)

    # Unmatched image produces no_fixture without predictions
    res = expect(
        send("owner", "POST", _analysis_url(case_id, img_id), json={"intent": "run"}),
        200,
    )
    assert res.json()["status"] == "no_fixture"
    assert "predictions" not in res.json()


def test_process_analysis_rejects_stale_image_id_after_replace(xray):
    _engine, _users, send, _root = xray
    case_id, _ = _create(send, "owner")
    first_id = image_id(
        write(send, f"/api/medical-record/cases/{case_id}/xray", pixels=90)
    )
    second_id = image_id(
        write(
            send,
            f"/api/medical-record/cases/{case_id}/xray/{first_id}",
            pixels=95,
            method="PUT",
        ),
        200,
    )

    expect(send("owner", "GET", _analysis_url(case_id, first_id)), 404)
    expect(
        send("owner", "POST", _analysis_url(case_id, first_id), json={"intent": "run"}),
        404,
    )
    expect(send("owner", "GET", _analysis_url(case_id, second_id)), 200)


def test_rotated_exif_jpeg_normalizes_and_matches_mock_roi(xray):
    _engine, _users, send, _root = xray
    case_id, _ = _create(send, "owner")
    jpeg_bytes = (_FIXTURES_DIR / "synthetic_cxr_rotated_exif.jpg").read_bytes()
    uploaded = expect(
        write(send, f"/api/medical-record/cases/{case_id}/xray", data=jpeg_bytes),
        201,
    ).json()["image"]
    img_id = uploaded["imageId"]
    assert (uploaded["width"], uploaded["height"]) == (480, 640)
    assert uploaded["sourceOrientation"] == 6

    content_res = expect(
        send(
            "owner", "GET", f"/api/medical-record/cases/{case_id}/xray/{img_id}/content"
        ),
        200,
    )
    with Image.open(BytesIO(content_res.content)) as rendered:
        assert rendered.size == (480, 640)

    analyzed = expect(
        send("owner", "POST", _analysis_url(case_id, img_id), json={"intent": "run"}),
        200,
    ).json()
    assert analyzed["status"] == "succeeded"
    opacity = next(p for p in analyzed["predictions"] if p["label"] == "Lung Opacity")
    assert opacity["score"] == 0.81
    assert len(opacity["rois"]) == 1


def test_active_attempt_is_not_mistaken_for_interrupted_on_concurrent_get_and_post(
    xray, monkeypatch
):
    _engine, _users, send, _root = xray
    case_id, _ = _create(send, "owner")
    primary_bytes = (_FIXTURES_DIR / "synthetic_cxr_primary.png").read_bytes()
    img_id = image_id(
        write(send, f"/api/medical-record/cases/{case_id}/xray", data=primary_bytes)
    )

    entered = Event()
    release = Event()
    orig_analyze = MockXrayProvider.analyze

    def slow_analyze(self, source):
        entered.set()
        assert release.wait(timeout=5)
        return orig_analyze(self, source)

    monkeypatch.setattr(MockXrayProvider, "analyze", slow_analyze)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(
            send,
            "owner",
            "POST",
            _analysis_url(case_id, img_id),
            json={"intent": "run"},
        )
        assert entered.wait(timeout=5)
        concurrent_get = expect(
            send("owner", "GET", _analysis_url(case_id, img_id)), 200
        )
        concurrent_post = expect(
            send(
                "owner", "POST", _analysis_url(case_id, img_id), json={"intent": "run"}
            ),
            200,
        )
        concurrent_replace = expect(
            write(
                send,
                f"/api/medical-record/cases/{case_id}/xray/{img_id}",
                pixels=99,
                method="PUT",
            ),
            409,
        )
        assert concurrent_get.json()["status"] == "in_progress"
        assert concurrent_post.json()["status"] == "in_progress"
        assert concurrent_replace.json()["code"] == "REPLACE_NOT_ALLOWED"
        release.set()
        done = expect(first.result(timeout=5), 200)
        assert done.json()["status"] == "succeeded"


def test_content_read_audit_failure_and_revoked_access_safety(xray, monkeypatch):
    engine, users, send, _root = xray
    case_id, _ = _create(send, "owner")
    img_id = image_id(
        write(send, f"/api/medical-record/cases/{case_id}/xray", pixels=80)
    )
    member_id = users["doctor"]
    expect(
        send(
            "owner",
            "PUT",
            f"/api/medical-record/cases/{case_id}/members/{member_id}",
        ),
        204,
    )

    # 1. Separate-transaction audit failure returns 503 without leaking bytes.
    def fail_read_audit(*args, **kwargs):
        raise analysis.AuditWriteError()

    monkeypatch.setattr(images, "write_audit", fail_read_audit)
    failed_read = expect(
        send(
            "doctor",
            "GET",
            f"/api/medical-record/cases/{case_id}/xray/{img_id}/content",
        ),
        503,
    )
    assert failed_read.json()["code"] == "SERVICE_UNAVAILABLE"
    assert b"\x89PNG" not in failed_read.content
    monkeypatch.undo()

    # 2. Revoking membership denies content read (404) and records DENIED audit cleanly.
    expect(
        send(
            "owner",
            "DELETE",
            f"/api/medical-record/cases/{case_id}/members/{member_id}",
        ),
        204,
    )
    expect(
        send(
            "doctor",
            "GET",
            f"/api/medical-record/cases/{case_id}/xray/{img_id}/content",
        ),
        404,
    )
    with engine.connect() as conn:
        denied_row = conn.execute(
            select(AuditLog.id)
            .where(
                AuditLog.action == "XRAY_CONTENT_READ",
                AuditLog.outcome == "DENIED",
                AuditLog.actor_user_id == member_id,
            )
            .order_by(AuditLog.id.desc())
            .limit(1)
        ).first()
        assert denied_row is not None
