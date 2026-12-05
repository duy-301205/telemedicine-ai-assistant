import os
import stat
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from starlette.exceptions import HTTPException

from app.modules.documents.storage import MAX_PDF_BYTES, PrivateStorage
from app.modules.documents.validation import validate_pdf
from tests.test_medical_document_contract import pdf_bytes


def test_local_storage_never_overwrites_or_deletes_another_operation(tmp_path):
    storage = PrivateStorage(tmp_path)
    key = uuid4()
    with storage.stage() as stage:
        storage.append(stage, b"first")
        storage.publish(stage, key)
    with storage.stage() as stage:
        storage.append(stage, b"other")
        with pytest.raises(HTTPException) as denied:
            storage.publish(stage, key)
        assert denied.value.detail == "STORAGE_UNAVAILABLE"
        storage.discard_published(stage)
    assert storage.read(key, 5) == b"first"
    assert [p.name for p in tmp_path.iterdir()] == [f"{key.hex}.pdf"]


def test_local_storage_refuses_relative_root(tmp_path):
    with pytest.raises(HTTPException) as denied:
        PrivateStorage(tmp_path.name)
    assert denied.value.detail == "STORAGE_UNAVAILABLE"


def test_local_storage_refuses_links(tmp_path, monkeypatch):
    storage = PrivateStorage(tmp_path)
    key = uuid4()
    original = tmp_path / "unrelated"
    original.write_bytes(b"private")
    destination = tmp_path / f"{key.hex}.pdf"
    try:
        destination.symlink_to(original)
    except OSError:
        if os.name == "posix":
            raise
        # Exercise the Windows reparse branch without requiring symlink privilege.
        lstat = Path.lstat

        def reparse_stat(path):
            if path == destination:
                return SimpleNamespace(
                    st_mode=stat.S_IFREG,
                    st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT,
                )
            return lstat(path)

        monkeypatch.setattr(Path, "lstat", reparse_stat)
    else:
        assert destination.is_symlink()
    with pytest.raises(HTTPException) as denied:
        storage.read(key, len(b"private"))
    assert denied.value.detail == "STORAGE_UNAVAILABLE"


def test_validate_pdf_hash_and_upper_size_limit():
    from hashlib import sha256

    content = pdf_bytes()
    checked = validate_pdf(content)
    assert (checked.page_count, checked.size_bytes, checked.content_sha256) == (
        1,
        len(content),
        sha256(content).hexdigest(),
    )
    with pytest.raises(HTTPException) as denied:
        validate_pdf(b"x" * (MAX_PDF_BYTES + 1))
    assert denied.value.detail == "PDF_TOO_LARGE"
