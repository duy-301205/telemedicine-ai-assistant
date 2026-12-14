from contextlib import contextmanager
from io import BytesIO
from uuid import UUID

import pytest
from pypdf import PdfWriter
from sqlalchemy import select
from starlette.exceptions import HTTPException

from app.db.medical_record_models import MedicalDocument
from app.modules.documents import service
from app.modules.documents.storage import MAX_PDF_BYTES, PrivateStorage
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
from tests.test_medical_case_contract import _DOCUMENT, _enum, _resolve, live
from tests.test_medical_cases import _create, scenario, setup

__all__ = [
    "auth_clock",
    "auth_config",
    "auth_db_engine",
    "auth_env",
    "auth_production_http",
    "auth_schema",
    "live",
    "medical_schema",
    "scenario",
    "setup",
]


def pdf_bytes(pages=1, *, encrypted=False):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=100, height=100)
    if encrypted:
        writer.encrypt("synthetic")
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDICAL_RECORD_STORAGE_ROOT", str(tmp_path))
    return tmp_path


def _upload(send, path, content, actor="owner", **headers):
    request_headers = {
        "Content-Type": "application/pdf",
        "X-Original-Filename": "demo%20h%E1%BB%93%20s%C6%A1.pdf",
    } | headers
    return send(
        actor, "POST", f"{path}/documents", content=content, headers=request_headers
    )


@pytest.mark.parametrize(
    ("suffix", "method"), [("", "post"), ("/{documentId}/content", "get")]
)
def test_document_openapi_matches_status_headers_media_and_codes(live, suffix, method):
    path = "/api/medical-record/cases/{caseId}/documents" + suffix
    expected = _DOCUMENT["paths"][path][method]
    actual = live["paths"][path][method]
    assert expected["operationId"] == actual["operationId"]
    assert actual["security"] == _DOCUMENT["security"]
    expected_params = (
        _DOCUMENT["paths"][path].get("parameters", []) + expected["parameters"]
    )
    assert {
        (_resolve(_DOCUMENT, p)["in"], _resolve(_DOCUMENT, p)["name"])
        for p in expected_params
    } == {(p["in"], p["name"]) for p in actual["parameters"]}
    assert actual.get("requestBody") == expected.get("requestBody")
    assert set(actual["responses"]) == set(expected["responses"])
    for status, spec in expected["responses"].items():
        wanted = _resolve(_DOCUMENT, spec)
        found = actual["responses"][status]
        assert set(wanted["headers"]) == set(found["headers"])
        for key in wanted["headers"]:
            expected_header = _resolve(_DOCUMENT, wanted["headers"][key])["schema"]
            actual_header = _resolve(live, found["headers"][key])["schema"]
            assert actual_header["type"] == expected_header["type"]
            assert _enum(actual_header) == _enum(expected_header)
        if int(status) >= 400:
            a = wanted["content"]["application/json"]["schema"]
            b = found["content"]["application/json"]["schema"]
            assert set(a["required"]) == set(b["required"]) == {"code", "message"}
            assert _enum(a["properties"]["code"]) == _enum(b["properties"]["code"])
        elif method == "get":
            assert found["content"] == wanted["content"]


def test_private_upload_read_and_scoped_revoke(scenario, root):
    _, users, send, _ = scenario
    _, path = _create(send, "owner")
    _, other = _create(send, "owner")
    content = pdf_bytes(2)
    expect(_upload(send, path, content, actor=None), 401, "AUTHENTICATION_REQUIRED")
    expect(_upload(send, path, content, actor="admin"), 404, "NOT_FOUND")
    expect(
        _upload(send, path, content, **{"X-CSRF-Protection": "0"}), 403, "CSRF_REJECTED"
    )
    assert list(root.iterdir()) == []
    response = expect(_upload(send, path, content), 201)
    metadata = response.json()
    url = response.headers["Location"]
    assert url == f"{path}/documents/{metadata['id']}/content"
    assert metadata["original_filename"] == "demo hồ sơ.pdf"
    assert metadata["size_bytes"] == len(content) and metadata["page_count"] == 2
    assert set(metadata) == {
        "id",
        "case_id",
        "original_filename",
        "size_bytes",
        "page_count",
        "uploaded_at",
    }
    assert [p.name for p in root.iterdir()] == [f"{UUID(metadata['id']).hex}.pdf"]
    assert expect(send("owner", "GET", path), 200).json()["document"] == metadata
    partial = expect(send("owner", "GET", url, headers={"Range": "bytes=0-4"}), 206)
    assert partial.content == content[:5]
    assert partial.headers["Content-Type"] == "application/pdf"
    assert partial.headers["X-Content-Type-Options"] == "nosniff"
    assert partial.headers["Accept-Ranges"] == "bytes"
    assert partial.headers["Content-Range"] == f"bytes 0-4/{len(content)}"
    full = expect(send("owner", "GET", url), 200)
    assert full.content == content and full.headers["Content-Type"] == "application/pdf"
    assert full.headers["X-Content-Type-Options"] == "nosniff"
    assert full.headers["Accept-Ranges"] == "bytes"
    assert "Content-Range" not in full.headers
    expect(_upload(send, path, pdf_bytes()), 409, "DOCUMENT_ALREADY_EXISTS")
    expect(send("admin", "GET", url), 404, "NOT_FOUND")
    expect(send("owner", "GET", url.replace(path, other)), 404, "NOT_FOUND")
    expect(send(None, "GET", url), 401, "AUTHENTICATION_REQUIRED")
    membership = f"{path}/members/{users['staff']}"
    expect(send("owner", "PUT", membership), 204)
    expect(send("staff", "GET", url), 200)
    expect(send("owner", "DELETE", membership), 204)
    expect(send("staff", "GET", url), 404, "NOT_FOUND")
    public = send("owner", "GET", f"/{UUID(metadata['id']).hex}.pdf")
    assert public.status_code == 404
    assert public.content != content


def test_upload_validation_contract_and_empty_storage(scenario, root):
    _, _, send, _ = scenario
    _, path = _create(send, "owner")
    good = pdf_bytes()
    for body, headers, status, error in (
        (b"not a PDF", {}, 422, "INVALID_PDF"),
        (b"%PDF-1.7\ntruncated", {}, 422, "INVALID_PDF"),
        (pdf_bytes(3), {}, 422, "INVALID_PAGE_COUNT"),
        (pdf_bytes(encrypted=True), {}, 422, "ENCRYPTED_PDF"),
        (good, {"X-Original-Filename": "..%2Fsynthetic.pdf"}, 400, "INVALID_FILENAME"),
        (good, {"Content-Type": "text/plain"}, 415, "UNSUPPORTED_MEDIA_TYPE"),
        (good, {"Content-Encoding": "gzip"}, 415, "UNSUPPORTED_MEDIA_TYPE"),
        (good, {"Content-Length": str(MAX_PDF_BYTES + 1)}, 413, "PDF_TOO_LARGE"),
        (iter([b" " * MAX_PDF_BYTES, b"x"]), {}, 413, "PDF_TOO_LARGE"),
    ):
        expect(_upload(send, path, body, **headers), status, error)
        assert list(root.iterdir()) == []
    assert expect(send("owner", "GET", path), 200).json()["document"] is None


def test_concurrent_upload_publishes_one_document(scenario, root):
    engine, _, send, _ = scenario
    _, path = _create(send, "owner")
    one, two = pdf_bytes(), pdf_bytes(2)
    responses = simultaneous(
        lambda: _upload(send, path, one), lambda: _upload(send, path, two)
    )
    assert sorted(response.status_code for response in responses) == [201, 409]
    winner = next(
        index for index, response in enumerate(responses) if response.status_code == 201
    )
    assert (
        expect(send("owner", "GET", responses[winner].headers["Location"]), 200).content
        == (one, two)[winner]
    )
    with engine.connect() as connection:
        assert len(connection.scalars(select(MedicalDocument.id)).all()) == 1
    assert len(list(root.iterdir())) == 1


def test_upload_checks_access_before_body_and_rechecks_after_staging(scenario, root):
    _, users, send, _ = scenario
    _, path = _create(send, "owner")
    consumed = []

    def body():
        consumed.append(True)
        yield pdf_bytes()

    expect(_upload(send, path, body(), actor="staff"), 404, "NOT_FOUND")
    assert not consumed
    membership = f"{path}/members/{users['staff']}"
    expect(send("owner", "PUT", membership), 204)

    def revoke_during_body():
        expect(send("owner", "DELETE", membership), 204)
        yield pdf_bytes()

    expect(_upload(send, path, revoke_during_body(), actor="staff"), 404, "NOT_FOUND")
    assert list(root.iterdir()) == []
    assert expect(send("owner", "GET", path), 200).json()["document"] is None


@pytest.mark.parametrize("committed", [False, True])
def test_unknown_commit_reconciles_before_discarding(
    scenario, root, monkeypatch, committed
):
    engine, _, send, _ = scenario
    _, path = _create(send, "owner")
    original = service.authorized_case_mutation

    @contextmanager
    def report_uncertain(*args, **kwargs):
        with original(*args, **kwargs) as access:
            yield access
            if not committed:
                raise HTTPException(503, detail="SERVICE_UNAVAILABLE")
        raise HTTPException(503, detail="SERVICE_UNAVAILABLE")

    monkeypatch.setattr(service, "authorized_case_mutation", report_uncertain)
    content = pdf_bytes()
    expect(_upload(send, path, content), 503, "SERVICE_UNAVAILABLE")
    with engine.connect() as connection:
        row = connection.scalar(select(MedicalDocument.id))
    if committed:
        assert row is not None
        assert (
            expect(send("owner", "GET", f"{path}/documents/{row}/content"), 200).content
            == content
        )
        assert len(list(root.iterdir())) == 1
    else:
        assert row is None and list(root.iterdir()) == []


def test_publish_failure_rolls_back_and_cleans_owned_file(scenario, root, monkeypatch):
    _, _, send, _ = scenario
    _, path = _create(send, "owner")

    def disk_failure(_self):
        raise OSError("synthetic sync failure")

    monkeypatch.setattr(PrivateStorage, "_sync_directory", disk_failure)
    expect(_upload(send, path, pdf_bytes()), 503, "STORAGE_UNAVAILABLE")
    assert list(root.iterdir()) == []
    assert expect(send("owner", "GET", path), 200).json()["document"] is None
