from contextlib import contextmanager
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, NumberObject, StreamObject
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from app.db.medical_record_models import MedicalDocument
from app.modules.documents import service
from app.modules.documents.storage import MAX_PDF_BYTES
from tests.auth_fixtures import expect, simultaneous
from tests.test_case_authorization import (
    auth_clock,
    auth_config,
    auth_db_engine,
    auth_env,
    auth_production_http,
    auth_schema,
    medical_schema,
)
from tests.test_medical_cases import _create, scenario, setup
from tests.test_medical_document_contract import _upload, pdf_bytes, root

__all__ = [
    "auth_clock",
    "auth_config",
    "auth_db_engine",
    "auth_env",
    "auth_production_http",
    "auth_schema",
    "medical_schema",
    "root",
    "scenario",
    "setup",
]


def _image_only_pdf_bytes() -> bytes:
    """Create a valid 1-page PDF containing only a synthetic 1x1 image XObject."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=100, height=100)
    image = StreamObject()
    image.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(1),
            NameObject("/Height"): NumberObject(1),
            NameObject("/ColorSpace"): NameObject("/DeviceGray"),
            NameObject("/BitsPerComponent"): NumberObject(8),
        }
    )
    image.set_data(b"\x80")
    image_ref = writer._add_object(image)
    resources = DictionaryObject(
        {NameObject("/XObject"): DictionaryObject({NameObject("/Im0"): image_ref})}
    )
    page[NameObject("/Resources")] = resources
    content = StreamObject()
    content.set_data(b"q 50 0 0 50 25 25 cm /Im0 Do Q")
    page[NameObject("/Contents")] = writer._add_object(content)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def _padded_pdf_bytes(target_size: int) -> bytes:
    """Create a valid 1-page PDF padded with a trailing PDF comment to exact size."""
    base = pdf_bytes(1)
    assert len(base) < target_size
    padding = target_size - len(base)
    return base + b"%" + b"0" * (padding - 1)


def test_boundary_valid_pdfs_and_image_only_readback(scenario, root):
    _, _, send, _ = scenario
    one_page = pdf_bytes(1)
    two_page = pdf_bytes(2)
    image_pdf = _image_only_pdf_bytes()
    exact_max = _padded_pdf_bytes(MAX_PDF_BYTES)

    for content, expected_pages in (
        (one_page, 1),
        (two_page, 2),
        (pdf_bytes(5), 5),
        (pdf_bytes(10), 10),
        (pdf_bytes(20), 20),
        (image_pdf, 1),
        (exact_max, 1),
    ):
        _, path = _create(send, "owner")
        response = expect(_upload(send, path, content), 201)
        assert response.headers["Cache-Control"] == "no-store"
        meta = response.json()
        assert meta["size_bytes"] == len(content)
        assert meta["page_count"] == expected_pages
        read_res = expect(send("owner", "GET", response.headers["Location"]), 200)
        assert read_res.headers["Cache-Control"] == "no-store"
        assert read_res.headers["X-Content-Type-Options"] == "nosniff"
        assert read_res.content == content


def test_invalid_pdfs_and_headers_rejected_without_leaking_storage(scenario, root):
    _, _, send, _ = scenario
    _, path = _create(send, "owner")
    good = pdf_bytes(1)
    cases = [
        (b"", {}, 422, "INVALID_PDF"),
        (b"plain text disguised as pdf", {}, 422, "INVALID_PDF"),
        (b"%PDF-1.7\ncorrupted-body", {}, 422, "INVALID_PDF"),
        (pdf_bytes(0), {}, 422, "INVALID_PAGE_COUNT"),
        (pdf_bytes(encrypted=True), {}, 422, "ENCRYPTED_PDF"),
        (b"x" * (MAX_PDF_BYTES + 1), {}, 413, "PDF_TOO_LARGE"),
        (
            good,
            {"Content-Length": str(MAX_PDF_BYTES + 1)},
            413,
            "PDF_TOO_LARGE",
        ),
        (good, {"X-Original-Filename": ""}, 400, "INVALID_FILENAME"),
        (good, {"X-Original-Filename": "   "}, 400, "INVALID_FILENAME"),
        (good, {"X-Original-Filename": ".."}, 400, "INVALID_FILENAME"),
        (good, {"X-Original-Filename": "a%5Cb.pdf"}, 400, "INVALID_FILENAME"),
        (good, {"X-Original-Filename": "bad%ZZ.pdf"}, 400, "INVALID_FILENAME"),
        (good, {"X-Original-Filename": "a" * 256}, 400, "INVALID_FILENAME"),
        (
            good,
            {"Content-Type": "application/octet-stream"},
            415,
            "UNSUPPORTED_MEDIA_TYPE",
        ),
        (good, {"Content-Encoding": "deflate"}, 415, "UNSUPPORTED_MEDIA_TYPE"),
    ]
    for body, headers, status, code in cases:
        res = expect(_upload(send, path, body, **headers), status, code)
        assert res.headers["Cache-Control"] == "no-store"
        assert str(root) not in res.text
        assert list(root.iterdir()) == []
    assert expect(send("owner", "GET", path), 200).json()["document"] is None

    # Non-numeric Content-Length is also rejected by upload_headers directly.
    from starlette.datastructures import Headers

    from app.modules.documents.validation import upload_headers

    with pytest.raises(HTTPException) as bad_len:
        upload_headers(
            Headers(
                {
                    "content-type": "application/pdf",
                    "content-length": "abc",
                    "x-original-filename": "a.pdf",
                }
            )
        )
    assert (
        bad_len.value.status_code == 400 and bad_len.value.detail == "VALIDATION_ERROR"
    )


def test_same_filename_isolated_across_cases_and_409_preserves_original(scenario, root):
    _, _, send, _ = scenario
    _, case_a = _create(send, "owner")
    _, case_b = _create(send, "owner")
    pdf_a = pdf_bytes(1)
    pdf_b = pdf_bytes(2)

    res_a = expect(
        _upload(send, case_a, pdf_a, **{"X-Original-Filename": "shared.pdf"}), 201
    )
    res_b = expect(
        _upload(send, case_b, pdf_b, **{"X-Original-Filename": "shared.pdf"}), 201
    )
    meta_a = res_a.json()
    meta_b = res_b.json()
    assert meta_a["id"] != meta_b["id"]

    expect(
        _upload(send, case_a, pdf_b, **{"X-Original-Filename": "second.pdf"}),
        409,
        "DOCUMENT_ALREADY_EXISTS",
    )
    assert expect(send("owner", "GET", res_a.headers["Location"]), 200).content == pdf_a
    assert expect(send("owner", "GET", res_b.headers["Location"]), 200).content == pdf_b
    assert expect(send("owner", "GET", case_a), 200).json()["document"] == meta_a


def test_concurrent_uploads_into_empty_case_leave_single_complete_pdf(scenario, root):
    engine, _, send, _ = scenario
    _, path = _create(send, "owner")
    first = pdf_bytes(1)
    second = pdf_bytes(2)
    responses = simultaneous(
        lambda: _upload(send, path, first),
        lambda: _upload(send, path, second),
    )
    assert sorted(r.status_code for r in responses) == [201, 409]
    winner = next(i for i, r in enumerate(responses) if r.status_code == 201)
    expected = (first, second)[winner]
    assert (
        expect(send("owner", "GET", responses[winner].headers["Location"]), 200).content
        == expected
    )
    with engine.connect() as connection:
        assert len(connection.scalars(select(MedicalDocument.id)).all()) == 1
    assert len(list(root.iterdir())) == 1


def test_db_failure_rolls_back_cleans_file_and_allows_retry(
    scenario, root, monkeypatch
):
    engine, _, send, _ = scenario
    _, path = _create(send, "owner")
    original = service.authorized_case_mutation
    fail_once = True

    @contextmanager
    def fail_on_exit(*args, **kwargs):
        nonlocal fail_once
        with original(*args, **kwargs) as access:
            yield access
            if fail_once:
                fail_once = False
                raise SQLAlchemyError("synthetic db failure")

    monkeypatch.setattr(service, "authorized_case_mutation", fail_on_exit)
    res = expect(_upload(send, path, pdf_bytes(1)), 503, "SERVICE_UNAVAILABLE")
    assert str(root) not in res.text
    assert list(root.iterdir()) == []
    with engine.connect() as connection:
        assert connection.scalars(select(MedicalDocument.id)).all() == []

    # Retry succeeds with a clean state.
    content = pdf_bytes(2)
    ok = expect(_upload(send, path, content), 201)
    assert expect(send("owner", "GET", ok.headers["Location"]), 200).content == content


def test_storage_root_missing_and_corrupted_file_return_503_safely(
    scenario, root, monkeypatch
):
    _, _, send, _ = scenario
    _, path = _create(send, "owner")
    content = pdf_bytes(1)
    ok = expect(_upload(send, path, content), 201)
    loc = ok.headers["Location"]
    doc_id = UUID(ok.json()["id"])

    # Corrupt file on disk -> 503 STORAGE_UNAVAILABLE without leaking path/digest.
    stored = root / f"{doc_id.hex}.pdf"
    stored.write_bytes(b"corrupted" + content[9:])
    err = expect(send("owner", "GET", loc), 503, "STORAGE_UNAVAILABLE")
    assert str(root) not in err.text

    # Missing file on disk -> 503 STORAGE_UNAVAILABLE.
    stored.unlink()
    err2 = expect(send("owner", "GET", loc), 503, "STORAGE_UNAVAILABLE")
    assert str(root) not in err2.text

    # Missing storage root env -> 503 STORAGE_UNAVAILABLE on upload and read.
    monkeypatch.delenv("MEDICAL_RECORD_STORAGE_ROOT", raising=False)
    _, path2 = _create(send, "owner")
    expect(_upload(send, path2, content), 503, "STORAGE_UNAVAILABLE")
    expect(send("owner", "GET", loc), 503, "STORAGE_UNAVAILABLE")


def test_cross_case_admin_and_revoke_during_upload_commit(scenario, root):
    _, users, send, _ = scenario
    _, case_a = _create(send, "owner")
    _, case_b = _create(send, "owner")
    content_a = pdf_bytes(1)
    doc_a = expect(_upload(send, case_a, content_a), 201).json()
    url_a = f"{case_a}/documents/{doc_a['id']}/content"

    # Cross-case document ID, unknown IDs, ADMIN, and non-member DOCTOR/STAFF.
    expect(
        send("owner", "GET", f"{case_b}/documents/{doc_a['id']}/content"),
        404,
        "NOT_FOUND",
    )
    expect(
        send("owner", "GET", f"{case_a}/documents/{uuid4()}/content"), 404, "NOT_FOUND"
    )
    expect(send("admin", "GET", url_a), 404, "NOT_FOUND")
    expect(_upload(send, case_b, content_a, actor="admin"), 404, "NOT_FOUND")
    expect(send("doctor", "GET", url_a), 404, "NOT_FOUND")
    expect(send("staff", "GET", url_a), 404, "NOT_FOUND")
    expect(send(None, "GET", url_a), 401, "AUTHENTICATION_REQUIRED")

    # Revoke member between body staging and commit on case_b.
    membership = f"{case_b}/members/{users['staff']}"
    expect(send("owner", "PUT", membership), 204)

    def revoke_mid_stream():
        expect(send("owner", "DELETE", membership), 204)
        yield pdf_bytes(1)

    expect(_upload(send, case_b, revoke_mid_stream(), actor="staff"), 404, "NOT_FOUND")
    assert expect(send("owner", "GET", case_b), 200).json()["document"] is None
    assert len(list(root.iterdir())) == 1

    # Private storage: direct path or Range request never bypasses or leaks.
    assert send("owner", "GET", f"/{UUID(doc_a['id']).hex}.pdf").status_code == 404
    partial = expect(send("owner", "GET", url_a, headers={"Range": "bytes=0-10"}), 206)
    assert partial.content == content_a[:11]
    assert partial.headers["Accept-Ranges"] == "bytes"
    assert partial.headers["Content-Range"] == f"bytes 0-10/{len(content_a)}"
    assert partial.headers["Content-Length"] == "11"
    unsatisfiable = expect(
        send("owner", "GET", url_a, headers={"Range": f"bytes={len(content_a)}-"}),
        416,
    )
    assert unsatisfiable.headers["Content-Range"] == f"bytes */{len(content_a)}"
    full = expect(send("owner", "GET", url_a), 200)
    assert full.content == content_a
    assert full.headers["Accept-Ranges"] == "bytes"
    assert "Content-Range" not in full.headers
