import asyncio
import hashlib
import os
from uuid import uuid4

import pytest
from starlette.exceptions import HTTPException

from app.modules.xray.storage import XrayStorage


def test_publish_integrity_no_overwrite_and_cleanup(tmp_path):
    storage = XrayStorage(tmp_path)
    ident = uuid4()
    with storage.stage() as stage:
        storage.append(stage, b"original")
        storage.publish(stage, ident)
        assert (
            storage.read_verified(ident, 8, hashlib.sha256(b"original").hexdigest())
            == b"original"
        )
    with storage.stage() as stage:
        storage.append(stage, b"replacement")
        with pytest.raises(HTTPException):
            storage.publish(stage, ident)
    assert storage.read(ident, 8) == b"original"
    with pytest.raises(HTTPException):
        storage.read_verified(ident, 8, "0" * 64)
    assert sorted(p.name for p in tmp_path.iterdir()) == [f"{ident.hex}.png"]


def test_publish_failure_and_staging_rollback(tmp_path, monkeypatch):
    storage = XrayStorage(tmp_path)

    def fail(*args):
        raise OSError("synthetic failure")

    monkeypatch.setattr(storage, "_sync_directory", fail)
    with storage.stage() as stage:
        with storage.output(stage) as output:
            output.write(b"data")
        with pytest.raises(HTTPException):
            storage.publish(stage, uuid4())
        assert stage.published.exists()
        storage.discard_published(stage)
    assert list(tmp_path.iterdir()) == []


def test_sweep_limits_names_and_never_unlinks_link(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    storage = XrayStorage(root)
    referenced, orphan, link = uuid4(), uuid4(), uuid4()
    for name in (
        f"{referenced.hex}.png",
        f"{orphan.hex}.png",
        f".stage-{uuid4().hex}",
        "unrelated.pdf",
    ):
        (root / name).write_bytes(b"x")
    target = tmp_path / "outside"
    target.write_bytes(b"outside")
    path = root / f"{link.hex}.png"
    try:
        path.symlink_to(target)
    except OSError:
        if os.name == "posix":
            raise
        path.write_bytes(b"stand-in")
        real = os.lstat
        from app.modules.documents import storage as pdf_storage

        original = pdf_storage._is_link
        link_info = real(path)
        monkeypatch.setattr(
            pdf_storage,
            "_is_link",
            lambda info: os.path.samestat(info, link_info) or original(info),
        )
    else:
        assert path.is_symlink()
    with pytest.raises(HTTPException):
        storage.read(link, 7)
    with pytest.raises(HTTPException):
        XrayStorage(root / ".." / "root")
    storage.sweep_offline({referenced})
    assert set(p.name for p in root.iterdir()) == {
        f"{referenced.hex}.png",
        "unrelated.pdf",
        path.name,
    }
    assert target.read_bytes() == b"outside"


def test_cleanup_failure_defers_and_logs_safely(tmp_path, monkeypatch, caplog):
    storage = XrayStorage(tmp_path)
    ident = uuid4()
    target = tmp_path / f"{ident.hex}.png"
    target.write_bytes(b"image")

    def fail(*args, **kwargs):
        raise PermissionError(str(target))

    monkeypatch.setattr(type(target), "unlink", fail)
    storage.remove_replaced(ident)
    assert target.exists()
    assert "XRAY_STORAGE_CLEANUP_DEFERRED" in caplog.text
    assert str(target) not in caplog.text


def test_cancelled_request_removes_both_stages(tmp_path):
    from app.modules.xray.router import _stage

    async def drive():
        storage = XrayStorage(tmp_path)
        ready = asyncio.Event()

        async def request():
            async with _stage(storage), _stage(storage):
                ready.set()
                await asyncio.Event().wait()

        task = asyncio.create_task(request())
        await ready.wait()
        assert len(list(tmp_path.iterdir())) == 2
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert list(tmp_path.iterdir()) == []

    asyncio.run(drive())
