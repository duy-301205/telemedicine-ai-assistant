import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from threading import Event
from uuid import UUID, uuid4

import pytest
from PIL import Image
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.db.auth_models import AuditLog
from app.db.medical_record_models import MedicalCaseMember
from app.db.xray_models import XrayAnalysis
from app.modules.xray import images
from app.modules.xray.config import MAX_SOURCE_BYTES
from app.modules.xray.storage import XrayStorage
from tests.auth_fixtures import expect, simultaneous
from tests.test_medical_cases import (
    _create,
    auth_clock,
    auth_config,
    auth_db_engine,
    auth_env,
    auth_production_http,
    auth_schema,
    medical_schema,
    scenario,
    setup,
)
from tests.test_xray_models import apply_xray
from tests.test_xray_validation import png_bytes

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
]
_HEADERS = {"Content-Type": "application/octet-stream", "X-Xray-PA": "true"}


@pytest.fixture
def xray(scenario, tmp_path, monkeypatch):
    engine, users, send, new_session = scenario
    with engine.begin() as conn:
        apply_xray(conn)
    root = tmp_path / "xray"
    root.mkdir()
    monkeypatch.setenv("X_RAY_STORAGE_ROOT", str(root))
    return engine, users, send, root


def write(
    send, base, pixels=100, *, actor="owner", method="POST", data=None, headers=None
):
    return send(
        actor,
        method,
        base,
        content=png_bytes(pixels) if data is None else data,
        headers=_HEADERS | (headers or {}),
    )


def image_id(response, status=201):
    return expect(response, status).json()["image"]["imageId"]


def error(response, status, code):
    expect(response, status)
    assert response.json()["code"] == code
    assert set(response.json()) == {"code", "message"}
    assert response.headers["cache-control"] == "no-store"


def test_six_runtime_operations_match_contract(auth_production_http):
    contract = json.loads(
        (
            Path(__file__).resolve().parents[2]
            / "specs/004-xray-management/contracts/xray-management.openapi.json"
        ).read_text(encoding="utf-8")
    )
    actual = auth_production_http.app.openapi()
    count = 0
    for path, methods in contract["paths"].items():
        for method, operation in methods.items():
            if method not in {"get", "post", "put"}:
                continue
            count += 1
            runtime = actual["paths"][path][method]
            assert runtime["operationId"] == operation["operationId"]
            assert set(runtime["responses"]) == set(operation["responses"])
            for status, response in operation["responses"].items():
                observed = runtime["responses"][status]
                assert "Cache-Control" in observed["headers"]
                if int(status) < 400:
                    assert set(observed["content"]) == set(response["content"])
                    assert set(observed["headers"]) == set(response["headers"])
                else:
                    name = response["$ref"].rsplit("/", 1)[1]
                    expected = contract["components"]["responses"][name]["content"][
                        "application/json"
                    ]["schema"]["properties"]["code"]["enum"]
                    codes = observed["content"]["application/json"]["schema"][
                        "properties"
                    ]["code"]
                    assert set(codes.get("enum", [codes.get("const")])) == set(expected)
    assert count == 6


def test_upload_replace_retrieve_and_audit(xray):
    engine, users, send, root = xray
    case, path = _create(send, "staff", users["owner"])
    base = path + "/xray"
    assert expect(send("staff", "GET", base), 200).json() == {"image": None}
    response = write(
        send, base, actor="staff", headers={"X-Original-Filename": "wrong.exe"}
    )
    old_id = image_id(response)
    meta = response.json()["image"]
    assert set(meta) == {
        "imageId",
        "mediaType",
        "sizeBytes",
        "width",
        "height",
        "paConfirmed",
        "uploadedAt",
        "uploadedBy",
        "sourceOrientation",
    }
    assert meta["uploadedBy"] == str(users["staff"])
    content_path = response.headers["location"]
    assert content_path == base + "/" + old_id + "/content"
    assert expect(send("owner", "GET", base), 200).json() == response.json()
    data = expect(send("staff", "GET", content_path), 200)
    assert data.headers["x-content-type-options"] == "nosniff"
    assert data.headers["cache-control"] == "no-store"
    assert data.headers["content-type"] == "image/png"
    with Image.open(BytesIO(data.content)) as image:
        assert image.getpixel((0, 0)) == 100
    error(write(send, base), 409, "XRAY_IMAGE_EXISTS")
    error(write(send, base + "/" + old_id, method="PUT"), 409, "XRAY_DUPLICATE")
    replacement = write(send, base + "/" + old_id, 190, method="PUT")
    new_id = image_id(replacement, 200)
    assert new_id != old_id
    error(send("owner", "GET", content_path), 404, "NOT_FOUND")
    assert expect(send("owner", "GET", base), 200).json() == replacement.json()
    assert {p.name for p in root.iterdir()} == {UUID(new_id).hex + ".png"}
    with engine.connect() as conn:
        table = AuditLog.__table__
        events = (
            conn.execute(
                select(
                    table.c.action,
                    table.c.outcome,
                    table.c.case_id,
                    table.c.previous_xray_image_id,
                    table.c.xray_image_id,
                    table.c.reason_code,
                ).where(table.c.action.like("XRAY_%"))
            )
            .mappings()
            .all()
        )
    assert {(e["action"], e["outcome"]) for e in events} >= {
        ("XRAY_UPLOAD", "SUCCESS"),
        ("XRAY_CONTENT_READ", "SUCCESS"),
        ("XRAY_REPLACE", "SUCCESS"),
        ("XRAY_UPLOAD", "FAILURE"),
        ("XRAY_REPLACE", "FAILURE"),
        ("XRAY_CONTENT_READ", "DENIED"),
    }
    replacement_event = next(
        e for e in events if e["action"] == "XRAY_REPLACE" and e["outcome"] == "SUCCESS"
    )
    assert replacement_event["case_id"] == UUID(case)
    assert replacement_event["previous_xray_image_id"] == UUID(old_id)
    assert replacement_event["xray_image_id"] == UUID(new_id)
    assert all(e["reason_code"] is None for e in events)


def test_denied_cross_case_and_revoked_during_replace(xray, monkeypatch):
    engine, users, send, root = xray
    case, path = _create(send, "staff", users["owner"])
    base = path + "/xray"
    previous = image_id(write(send, base))
    _, other_path = _create(send, "doctor")
    error(send("admin", "GET", base), 404, "NOT_FOUND")
    error(send("doctor", "GET", base + "/" + previous + "/content"), 404, "NOT_FOUND")
    error(
        send("owner", "GET", other_path + "/xray/" + previous + "/content"),
        404,
        "NOT_FOUND",
    )
    error(send("anonymous", "GET", base), 401, "AUTHENTICATION_REQUIRED")
    original = images.save_image

    def revoke(*args):
        members = MedicalCaseMember.__table__
        with engine.begin() as conn:
            conn.execute(members.delete().where(members.c.case_id == UUID(case)))
        return original(*args)

    monkeypatch.setattr(images, "save_image", revoke)
    error(
        write(send, base + "/" + previous, 42, actor="staff", method="PUT"),
        404,
        "NOT_FOUND",
    )
    assert (
        expect(send("owner", "GET", base), 200).json()["image"]["imageId"] == previous
    )
    assert len(list(root.iterdir())) == 1


def test_body_stream_limit_and_cleanup(xray):
    _, _, send, root = xray
    _, path = _create(send, "owner")
    base = path + "/xray"
    error(
        write(send, base, headers={"X-Xray-PA": "false"}),
        400,
        "XRAY_PA_CONFIRMATION_REQUIRED",
    )
    error(
        write(
            send,
            base,
            data=b"not an image",
            headers={"X-Original-Filename": "fake.png"},
        ),
        415,
        "UNSUPPORTED_XRAY_FORMAT",
    )
    error(
        write(send, base, data=iter([b"x" * MAX_SOURCE_BYTES, b"x"])),
        413,
        "XRAY_BODY_TOO_LARGE",
    )
    error(write(send, base, data=png_bytes()[:-10]), 422, "INVALID_XRAY_IMAGE")
    assert list(root.iterdir()) == []
    assert expect(send("owner", "GET", base), 200).json() == {"image": None}


def test_concurrent_upload_replace_and_latch(xray):
    engine, _, send, root = xray
    _, path = _create(send, "owner")
    base = path + "/xray"
    outcomes = sorted(
        simultaneous(lambda: write(send, base, 19), lambda: write(send, base, 39)),
        key=lambda response: response.status_code,
    )
    first = image_id(outcomes[0])
    error(outcomes[1], 409, "XRAY_IMAGE_EXISTS")
    target = base + "/" + first
    outcomes = sorted(
        simultaneous(
            lambda: write(send, target, 80, method="PUT"),
            lambda: write(send, target, 81, method="PUT"),
        ),
        key=lambda response: response.status_code,
    )
    current = image_id(outcomes[0], 200)
    error(outcomes[1], 404, "NOT_FOUND")
    with engine.begin() as conn:
        conn.execute(
            XrayAnalysis.__table__.insert().values(
                image_id=UUID(current),
                status="in_progress",
                attempt_id=uuid4(),
                provider_id="mock",
                provider_version="1",
                started_at=datetime.now(UTC),
            )
        )
    error(write(send, target, 84, method="PUT"), 404, "NOT_FOUND")
    error(
        write(send, base + "/" + current, 84, method="PUT"), 409, "REPLACE_NOT_ALLOWED"
    )
    current_content = expect(
        send("owner", "GET", base + "/" + current + "/content"), 200
    ).content
    next(p for p in root.iterdir() if p.suffix == ".png").write_bytes(
        b"x" * len(current_content)
    )
    error(
        send("owner", "GET", base + "/" + current + "/content"),
        503,
        "STORAGE_UNAVAILABLE",
    )


@pytest.mark.parametrize("committed", [False, True])
def test_replace_uncertain_commit_reconciles_current_file(xray, monkeypatch, committed):
    _, _, send, root = xray
    _, path = _create(send, "owner")
    base = path + "/xray"
    previous = image_id(write(send, base))
    real = images.authorized_xray_mutation

    @contextmanager
    def unknown(*args):
        with real(*args) as state:
            yield state
            if not committed:
                raise SQLAlchemyError("simulated uncertain rollback")
        raise SQLAlchemyError("simulated dropped commit acknowledgment")

    monkeypatch.setattr(images, "authorized_xray_mutation", unknown)
    error(
        write(send, base + "/" + previous, 90, method="PUT"), 503, "SERVICE_UNAVAILABLE"
    )
    current = expect(send("owner", "GET", base), 200).json()["image"]["imageId"]
    assert (current != previous) == committed
    assert {p.name for p in root.iterdir()} == {UUID(current).hex + ".png"}
    expect(send("owner", "GET", base + "/" + current + "/content"), 200)


def test_committed_replace_success_survives_cleanup_failure(xray, monkeypatch):
    _, _, send, root = xray
    _, path = _create(send, "owner")
    base = path + "/xray"
    previous = image_id(write(send, base))
    real = Path.unlink

    def fail_old(path, *args, **kwargs):
        if path.name == UUID(previous).hex + ".png":
            raise PermissionError("synthetic failure")
        return real(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", fail_old)
        current = image_id(write(send, base + "/" + previous, 90, method="PUT"), 200)
    assert len(list(root.iterdir())) == 2
    error(send("owner", "GET", base + "/" + previous + "/content"), 404, "NOT_FOUND")
    XrayStorage(root).sweep_offline({UUID(current)})
    assert {p.name for p in root.iterdir()} == {UUID(current).hex + ".png"}


def test_two_staging_slots_and_cleanup(xray, monkeypatch):
    from app.modules.xray import router

    _, _, send, root = xray
    paths = [_create(send, "owner")[1] + "/xray" for _ in range(3)]
    original = router._normalize_staged
    entered = [Event(), Event()]
    release = Event()
    fixture = png_bytes(size=(4096, 4096))

    def hold(storage, source, destination, digest):
        event = entered[0] if not entered[0].is_set() else entered[1]
        event.set()
        assert release.wait(timeout=10)
        return original(storage, source, destination, digest)

    monkeypatch.setattr(router, "_normalize_staged", hold)
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(write, send, paths[0], data=fixture)
        second = None
        try:
            assert entered[0].wait(timeout=10)
            second = executor.submit(write, send, paths[1], data=fixture)
            assert entered[1].wait(timeout=10)
            stages = list(root.glob(".stage-*"))
            assert len(stages) == 4
            assert sum(f.stat().st_size for f in stages) == 2 * len(fixture)
            error(write(send, paths[2], data=fixture), 503, "SERVICE_UNAVAILABLE")
            assert set(root.iterdir()) == set(stages)
        finally:
            release.set()
        image_id(first.result(timeout=20))
        assert second is not None
        image_id(second.result(timeout=20))
    assert len(list(root.glob("*.png"))) == 2
    assert list(root.glob(".stage-*")) == []
    image_id(write(send, paths[2]))


def test_read_serializes_with_replace_and_returns_bytes_for_exact_id(xray, monkeypatch):
    _, _, send, root = xray
    _, path = _create(send, "owner")
    base = path + "/xray"
    previous = image_id(write(send, base, 100))
    old_path = base + "/" + previous + "/content"
    read_started, release_read, write_started, published = (Event() for _ in range(4))
    real_read, real_publish = XrayStorage.read_verified, XrayStorage.publish
    real_save = images.save_image

    def hold_read(self, *args):
        read_started.set()
        assert release_read.wait(timeout=10)
        return real_read(self, *args)

    def track_publish(self, *args):
        published.set()
        return real_publish(self, *args)

    def track_write(*args):
        write_started.set()
        return real_save(*args)

    monkeypatch.setattr(XrayStorage, "read_verified", hold_read)
    monkeypatch.setattr(XrayStorage, "publish", track_publish)
    monkeypatch.setattr(images, "save_image", track_write)
    with ThreadPoolExecutor(max_workers=2) as executor:
        read = executor.submit(send, "owner", "GET", old_path)
        try:
            assert read_started.wait(timeout=10)
            replace = executor.submit(
                write, send, base + "/" + previous, 190, method="PUT"
            )
            assert write_started.wait(timeout=10)
            assert not published.wait(timeout=0.2)
            assert (root / (UUID(previous).hex + ".png")).exists()
        finally:
            release_read.set()
        previous_response = expect(read.result(timeout=10), 200)
        changed = replace.result(timeout=10)
    current = image_id(changed, 200)
    assert current != previous
    with Image.open(BytesIO(previous_response.content)) as image:
        assert image.getpixel((0, 0)) == 100
    error(send("owner", "GET", old_path), 404, "NOT_FOUND")


def test_commit_unknown_db_unavailable_defers_cleanup(xray, monkeypatch):
    _, _, send, root = xray
    _, path = _create(send, "owner")
    base = path + "/xray"
    previous = image_id(write(send, base))
    real = images.authorized_xray_mutation

    @contextmanager
    def unknown(*args):
        with real(*args) as state:
            yield state
        raise SQLAlchemyError("simulated lost commit acknowledgment")

    def unavailable(*args):
        raise SQLAlchemyError("simulated reconciliation outage")

    with monkeypatch.context() as patch:
        patch.setattr(images, "authorized_xray_mutation", unknown)
        patch.setattr(images, "_lock_case", unavailable)
        error(
            write(send, base + "/" + previous, 190, method="PUT"),
            503,
            "SERVICE_UNAVAILABLE",
        )
    current = expect(send("owner", "GET", base), 200).json()["image"]["imageId"]
    assert current != previous
    assert {p.name for p in root.iterdir()} == {
        UUID(current).hex + ".png",
        UUID(previous).hex + ".png",
    }
    expect(send("owner", "GET", base + "/" + current + "/content"), 200)
    XrayStorage(root).sweep_offline({UUID(current)})
    assert {p.name for p in root.iterdir()} == {UUID(current).hex + ".png"}
