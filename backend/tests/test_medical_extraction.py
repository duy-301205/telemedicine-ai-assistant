import hashlib
import io
import json
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

import pytest
from pypdf import PdfReader
from sqlalchemy import select

from app.db.medical_record_models import MedicalExtraction
from app.modules.extraction import service
from app.modules.extraction.provider import (
    ExtractionResult,
    ExtractionUnavailableError,
)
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

_RUNTIME_FIXTURES = (
    Path(__file__).resolve().parents[1] / "app/modules/extraction/fixtures"
)
_INVALID_FIXTURES = (
    Path(__file__).resolve().parent / "fixtures/medical_record/invalid_citations.json"
)


def _page_texts(pdf_content: bytes) -> list[str]:
    with PdfReader(io.BytesIO(pdf_content), strict=True) as reader:
        return [" ".join((page.extract_text() or "").split()) for page in reader.pages]


def test_runtime_fixtures_cover_all_groups_and_match_pdf_sources():
    manifest = json.loads(
        (_RUNTIME_FIXTURES / "manifest.json").read_text(encoding="utf-8")
    )
    assert len(manifest["fixtures"]) >= 2
    seen_populated = set()
    saw_empty_group = False

    for pdf_name in ("synthetic_case_primary.pdf", "synthetic_case_rotated_crop.pdf"):
        raw_pdf = (_RUNTIME_FIXTURES / pdf_name).read_bytes()
        digest = hashlib.sha256(raw_pdf).hexdigest()
        assert digest in manifest["fixtures"]
        fixture_json = json.loads(
            (_RUNTIME_FIXTURES / manifest["fixtures"][digest]).read_text(
                encoding="utf-8"
            )
        )
        assert fixture_json["content_sha256"] == digest
        pages = _page_texts(raw_pdf)
        groups = fixture_json["groups"]
        assert tuple(groups) == service.GROUP_KEYS
        for key, items in groups.items():
            if items:
                seen_populated.add(key)
            else:
                saw_empty_group = True
            for item in items:
                citation = item["citation"]
                page_idx = citation["page"] - 1
                assert 0 <= page_idx < len(pages)
                rect = citation["rect"]
                assert 0.0 <= rect["left"] < rect["right"] <= 1.0
                assert 0.0 <= rect["top"] < rect["bottom"] <= 1.0
                assert " ".join(citation["source_text"].split()) in pages[page_idx]

    assert seen_populated == set(service.GROUP_KEYS)
    assert saw_empty_group


def test_hash_matching_filename_independence_and_modified_bytes(scenario, root):
    _, _, send, _ = scenario
    primary_pdf = (_RUNTIME_FIXTURES / "synthetic_case_primary.pdf").read_bytes()
    rotated_pdf = (_RUNTIME_FIXTURES / "synthetic_case_rotated_crop.pdf").read_bytes()

    # Upload primary PDF under a completely different filename -> still matches fixture.
    _, case_a = _create(send, "owner")
    doc_a = expect(
        _upload(send, case_a, primary_pdf, **{"X-Original-Filename": "renamed.pdf"}),
        201,
    ).json()
    res_a = expect(
        send("owner", "POST", f"{case_a}/documents/{doc_a['id']}/extraction"), 200
    ).json()
    assert res_a["status"] == "succeeded"
    assert res_a["groups"]["allergies"] == []
    assert res_a["groups"]["medications"][0]["citation"]["page"] == 2
    assert res_a["groups"]["symptoms"][0]["citation"]["document_id"] == doc_a["id"]

    # Upload rotated/cropped PDF -> matches its own fixture (allergies populated).
    _, case_b = _create(send, "owner")
    doc_b = expect(_upload(send, case_b, rotated_pdf), 201).json()
    res_b = expect(
        send("owner", "POST", f"{case_b}/documents/{doc_b['id']}/extraction"), 200
    ).json()
    assert res_b["status"] == "succeeded"
    assert len(res_b["groups"]["allergies"]) == 1
    assert res_b["groups"]["allergies"][0]["citation"]["document_id"] == doc_b["id"]

    # Modified byte under the exact same filename -> no_fixture, 0 citations, PDF readable.
    modified_pdf = primary_pdf + b"%modified"
    _, case_c = _create(send, "owner")
    doc_c = expect(
        _upload(
            send,
            case_c,
            modified_pdf,
            **{"X-Original-Filename": "synthetic_case_primary.pdf"},
        ),
        201,
    ).json()
    res_c = expect(
        send("owner", "POST", f"{case_c}/documents/{doc_c['id']}/extraction"), 200
    ).json()
    assert res_c == {
        "document_id": doc_c["id"],
        "source": "mock",
        "status": "no_fixture",
        "groups": {key: [] for key in service.GROUP_KEYS},
    }
    assert (
        expect(
            send("owner", "GET", f"{case_c}/documents/{doc_c['id']}/content"), 200
        ).content
        == modified_pdf
    )


def test_terminal_reuse_and_transient_error_retry_without_reupload(
    scenario, root, monkeypatch
):
    engine, _, send, _ = scenario
    primary_pdf = (_RUNTIME_FIXTURES / "synthetic_case_primary.pdf").read_bytes()
    _, path = _create(send, "owner")
    doc = expect(_upload(send, path, primary_pdf), 201).json()
    ext_url = f"{path}/documents/{doc['id']}/extraction"
    content_url = f"{path}/documents/{doc['id']}/content"

    # 1. Provider unavailable -> commits failed (retryable=True), PDF still readable.
    class UnavailableProvider:
        def extract(self, _doc):
            raise ExtractionUnavailableError("down")

    original_provider = service._DEFAULT_PROVIDER
    monkeypatch.setattr(service, "_DEFAULT_PROVIDER", UnavailableProvider())
    expect(send("owner", "POST", ext_url), 503, "EXTRACTION_UNAVAILABLE")
    assert expect(send("owner", "GET", content_url), 200).content == primary_pdf
    assert expect(send("owner", "GET", ext_url), 200).json()["error"] == {
        "code": "EXTRACTION_UNAVAILABLE",
        "retryable": True,
    }

    # 2. Storage unavailable during POST -> commits failed STORAGE_UNAVAILABLE.
    monkeypatch.setattr(service, "_DEFAULT_PROVIDER", original_provider)
    stored = root / f"{UUID(doc['id']).hex}.pdf"
    saved_bytes = stored.read_bytes()
    stored.write_bytes(b"tampered" + saved_bytes[8:])
    expect(send("owner", "POST", ext_url), 503, "STORAGE_UNAVAILABLE")
    assert expect(send("owner", "GET", ext_url), 200).json()["error"] == {
        "code": "STORAGE_UNAVAILABLE",
        "retryable": True,
    }

    # 3. Restore file -> retry POST succeeds without re-uploading PDF.
    stored.write_bytes(saved_bytes)
    ok = expect(send("owner", "POST", ext_url), 200).json()
    assert ok["status"] == "succeeded"

    # 4. Subsequent POST reuses persisted result without invoking provider again.
    class FailIfCalledProvider:
        def extract(self, _doc):
            raise AssertionError("Provider should not be called for terminal state")

    monkeypatch.setattr(service, "_DEFAULT_PROVIDER", FailIfCalledProvider())
    assert expect(send("owner", "POST", ext_url), 200).json() == ok

    with engine.connect() as connection:
        row = (
            connection.execute(
                select(MedicalExtraction).where(
                    MedicalExtraction.__table__.c.document_id == UUID(doc["id"])
                )
            )
            .mappings()
            .one()
        )
        assert row["status"] == "succeeded"
        assert row["error_code"] is None


@pytest.mark.parametrize(
    "case_key",
    [
        "page_out_of_range",
        "rect_inverted",
        "source_text_mismatch",
        "wrong_document_id",
        "missing_group_key",
    ],
)
def test_invalid_extraction_commits_failed_and_never_publishes(
    scenario, root, monkeypatch, case_key
):
    _, _, send, _ = scenario
    primary_pdf = (_RUNTIME_FIXTURES / "synthetic_case_primary.pdf").read_bytes()
    _, path = _create(send, "owner")
    doc = expect(_upload(send, path, primary_pdf), 201).json()
    ext_url = f"{path}/documents/{doc['id']}/extraction"
    bad_groups = json.loads(_INVALID_FIXTURES.read_text(encoding="utf-8"))[case_key]

    class BadProvider:
        def extract(self, _doc):
            return ExtractionResult(
                source="mock", outcome="succeeded", groups=bad_groups
            )

    monkeypatch.setattr(service, "_DEFAULT_PROVIDER", BadProvider())
    res = expect(send("owner", "POST", ext_url), 500, "INVALID_EXTRACTION")
    assert str(root) not in res.text
    assert expect(send("owner", "GET", ext_url), 200).json() == {
        "document_id": doc["id"],
        "source": "mock",
        "status": "failed",
        "error": {"code": "INVALID_EXTRACTION", "retryable": False},
    }
    assert (
        expect(
            send("owner", "GET", f"{path}/documents/{doc['id']}/content"), 200
        ).content
        == primary_pdf
    )


def test_non_finite_rect_rejected_as_invalid_extraction(scenario, root, monkeypatch):
    _, _, send, _ = scenario
    primary_pdf = (_RUNTIME_FIXTURES / "synthetic_case_primary.pdf").read_bytes()
    _, path = _create(send, "owner")
    doc = expect(_upload(send, path, primary_pdf), 201).json()
    ext_url = f"{path}/documents/{doc['id']}/extraction"

    class NanProvider:
        def extract(self, _doc):
            return ExtractionResult(
                source="mock",
                outcome="succeeded",
                groups={
                    "symptoms": [
                        {
                            "value": "Ho",
                            "citation": {
                                "page": 1,
                                "rect": {
                                    "left": float("nan"),
                                    "top": 0.1,
                                    "right": 0.5,
                                    "bottom": 0.2,
                                },
                                "source_text": "Trieu chung: Ho khan keo dai 5 ngay",
                            },
                        }
                    ],
                    "medical_history": [],
                    "medications": [],
                    "allergies": [],
                    "test_times": [],
                },
            )

    monkeypatch.setattr(service, "_DEFAULT_PROVIDER", NanProvider())
    expect(send("owner", "POST", ext_url), 500, "INVALID_EXTRACTION")


def test_concurrent_extractions_and_access_revocation(scenario, root, monkeypatch):
    _, users, send, _ = scenario
    primary_pdf = (_RUNTIME_FIXTURES / "synthetic_case_primary.pdf").read_bytes()
    _, case_a = _create(send, "owner")
    _, case_b = _create(send, "owner")
    doc_a = expect(_upload(send, case_a, primary_pdf), 201).json()
    doc_b = expect(_upload(send, case_b, pdf_bytes(1)), 201).json()
    ext_a = f"{case_a}/documents/{doc_a['id']}/extraction"

    # Cross-case and unauthorized actors.
    expect(
        send("owner", "GET", f"{case_b}/documents/{doc_a['id']}/extraction"),
        404,
        "NOT_FOUND",
    )
    expect(
        send("owner", "POST", f"{case_b}/documents/{doc_a['id']}/extraction"),
        404,
        "NOT_FOUND",
    )
    expect(send("doctor", "GET", ext_a), 404, "NOT_FOUND")
    expect(send("staff", "POST", ext_a), 404, "NOT_FOUND")

    # Grant membership -> staff can read and process; revoke -> 404.
    membership = f"{case_a}/members/{users['staff']}"
    expect(send("owner", "PUT", membership), 204)
    expect(send("staff", "GET", ext_a), 200)
    responses = simultaneous(
        lambda: send("owner", "POST", ext_a),
        lambda: send("staff", "POST", ext_a),
    )
    assert [r.status_code for r in responses] == [200, 200]
    assert responses[0].json() == responses[1].json()

    expect(send("owner", "DELETE", membership), 204)
    expect(send("staff", "GET", ext_a), 404, "NOT_FOUND")
    expect(send("staff", "POST", ext_a), 404, "NOT_FOUND")

    # Revoke between initial check and mutation lock on case_b.
    membership_b = f"{case_b}/members/{users['staff']}"
    expect(send("owner", "PUT", membership_b), 204)
    ext_b = f"{case_b}/documents/{doc_b['id']}/extraction"
    original_lock = service.authorized_case_mutation

    @contextmanager
    def revoke_before_lock(auth, cid, **kwargs):
        expect(send("owner", "DELETE", membership_b), 204)
        with original_lock(auth, cid, **kwargs) as access:
            yield access

    monkeypatch.setattr(service, "authorized_case_mutation", revoke_before_lock)
    expect(send("staff", "POST", ext_b), 404, "NOT_FOUND")
    monkeypatch.setattr(service, "authorized_case_mutation", original_lock)
    assert expect(send("owner", "GET", ext_b), 200).json()["status"] == "not_started"
