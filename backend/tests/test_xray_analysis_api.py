from pathlib import Path
from uuid import uuid4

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
