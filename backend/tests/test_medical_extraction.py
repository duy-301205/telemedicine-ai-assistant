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
from tests.test_gemini_extraction import setup as gemini_transport
from tests.test_medical_cases import _create, scenario, setup
from tests.test_medical_document_contract import _upload, pdf_bytes, root

__all__ = [
    "gemini_transport",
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


def test_gemini_constraints_pipeline_key_and_citation_adaptation(
    scenario, root, monkeypatch
):
    from datetime import UTC, datetime
    from uuid import uuid4

    from sqlalchemy.exc import IntegrityError

    from app.core.extraction_config import ExtractionConfig
    from app.modules.extraction.provider import (
        UnverifiedSourceError,
        adapt_grounded_groups,
        compute_pipeline_key,
    )

    cfg_a = ExtractionConfig(
        provider="gemini",
        api_key="secret-a",
        model="gemini-3.5-flash-lite",
        thinking_level="minimal",
        timeout_seconds=30.0,
        max_retries=1,
    )
    cfg_b = ExtractionConfig(
        provider="gemini",
        api_key="secret-b",
        model="gemini-3.5-flash-lite",
        thinking_level="minimal",
        timeout_seconds=30.0,
        max_retries=1,
    )
    assert compute_pipeline_key(cfg_a) == compute_pipeline_key(cfg_b)
    cfg_c = ExtractionConfig(
        provider="gemini",
        api_key="secret-b",
        model="gemini-3.5-flash-lite",
        thinking_level="minimal",
        timeout_seconds=45.0,
        max_retries=0,
    )
    assert compute_pipeline_key(cfg_a) != compute_pipeline_key(cfg_c)

    doc_id = uuid4()
    adjacent = adapt_grounded_groups(
        {
            "symptoms": {
                "items": [
                    {
                        "value": "Ho khan",
                        "verified": True,
                        "semantic_validation": "passed",
                        "evidence": [
                            {
                                "page": 1,
                                "rect": {
                                    "left": 0.1,
                                    "top": 0.1,
                                    "right": 0.3,
                                    "bottom": 0.12,
                                },
                                "source_text": "Ho",
                            },
                            {
                                "page": 1,
                                "rect": {
                                    "left": 0.32,
                                    "top": 0.1,
                                    "right": 0.5,
                                    "bottom": 0.12,
                                },
                                "source_text": "khan",
                            },
                        ],
                    }
                ]
            }
        },
        doc_id,
    )
    item = adjacent["symptoms"][0]
    assert item["value"] == "Ho khan"
    assert item["citation"]["source_text"] == "Ho"
    (second,) = item["additional_citations"]
    assert second["source_text"] == "khan"
    assert second["rect"] == {"left": 0.32, "top": 0.1, "right": 0.5, "bottom": 0.12}
    assert adjacent["symptoms"][0]["citation"]["rect"] == {
        "left": 0.1,
        "top": 0.1,
        "right": 0.3,
        "bottom": 0.12,
    }

    spans = adapt_grounded_groups(
        {
            "symptoms": {
                "items": [
                    {
                        "value": "mệt mỏi",
                        "single_citation_eligible": False,
                        "verified": True,
                        "semantic_validation": "passed",
                        "evidence": [
                            {
                                "page": 1,
                                "source_text": "Bệnh nhân cảm thấy mệt mỏi từ",
                                "spans": [
                                    {
                                        "start": 0,
                                        "end": 1,
                                        "rect": {
                                            "left": 0.1,
                                            "top": 0.2,
                                            "right": 0.2,
                                            "bottom": 0.22,
                                        },
                                    },
                                    {
                                        "start": 1,
                                        "end": 2,
                                        "rect": {
                                            "left": 0.2,
                                            "top": 0.2,
                                            "right": 0.45,
                                            "bottom": 0.22,
                                        },
                                    },
                                ],
                            },
                            {
                                "page": 1,
                                "source_text": "ngày 10/12/2026.",
                                "spans": (
                                    {
                                        "start": 0,
                                        "end": 1,
                                        "rect": {
                                            "left": 0.1,
                                            "top": 0.225,
                                            "right": 0.3,
                                            "bottom": 0.245,
                                        },
                                    },
                                ),
                            },
                        ],
                    }
                ]
            }
        },
        doc_id,
    )
    first = spans["symptoms"][0]["citation"]
    (second,) = spans["symptoms"][0]["additional_citations"]
    assert first["rect"] == {"left": 0.1, "top": 0.2, "right": 0.45, "bottom": 0.22}
    assert second["rect"] == {"left": 0.1, "top": 0.225, "right": 0.3, "bottom": 0.245}
    assert first["source_text"] == "Bệnh nhân cảm thấy mệt mỏi từ"
    assert second["source_text"] == "ngày 10/12/2026."
    with pytest.raises(UnverifiedSourceError, match="Unverified multi-region"):
        adapt_grounded_groups(
            {
                "symptoms": {
                    "items": [
                        {
                            "value": "Ho khan",
                            "evidence": [
                                item["citation"],
                                *item["additional_citations"],
                            ],
                        }
                    ]
                }
            },
            doc_id,
        )

    with pytest.raises(UnverifiedSourceError):
        adapt_grounded_groups(
            {
                "symptoms": {
                    "items": [
                        {
                            "value": "Ho",
                            "evidence": [
                                {
                                    "page": 1,
                                    "rect": {
                                        "left": 0.1,
                                        "top": 0.1,
                                        "right": 0.2,
                                        "bottom": 0.12,
                                    },
                                    "source_text": "A",
                                },
                                {
                                    "page": 1,
                                    "rect": {
                                        "left": 0.1,
                                        "top": 0.6,
                                        "right": 0.2,
                                        "bottom": 0.62,
                                    },
                                    "source_text": "B",
                                },
                            ],
                        }
                    ]
                }
            },
            doc_id,
        )

    # PostgreSQL CHECK constraint rejects gemini row without pipeline_key.
    engine, _, send, _ = scenario
    primary_pdf = (_RUNTIME_FIXTURES / "synthetic_case_primary.pdf").read_bytes()
    _, path = _create(send, "owner")
    doc = expect(_upload(send, path, primary_pdf), 201).json()
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(
                MedicalExtraction.__table__.insert().values(
                    document_id=UUID(doc["id"]),
                    source="gemini",
                    status="succeeded",
                    groups=service._empty_groups(),
                    updated_at=datetime(2026, 12, 14, tzinfo=UTC),
                )
            )


def test_gemini_two_tx_split_preserve_previous_and_error_mapping(
    scenario, root, monkeypatch
):
    from datetime import UTC, datetime

    from sqlalchemy import event

    from app.modules.extraction.provider import (
        ExtractionQuotaError,
        ExtractionTimeoutError,
        GeminiRealExtractionProvider,
        UnsupportedDocumentError,
        UnverifiedSourceError,
    )

    engine, _, send, _ = scenario
    primary_pdf = (_RUNTIME_FIXTURES / "synthetic_case_primary.pdf").read_bytes()
    _, path = _create(send, "owner")
    doc_ok = expect(_upload(send, path, primary_pdf), 201).json()
    ext_url = f"{path}/documents/{doc_ok['id']}/extraction"

    manifest_path = root / "synthetic_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": 1,
                "documents": [
                    {
                        "sha256": hashlib.sha256(primary_pdf).hexdigest(),
                        "synthetic_confirmed": True,
                        "cloud_approved": True,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("MEDICAL_RECORD_AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-key-do-not-use")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "low")
    monkeypatch.setenv("MEDICAL_RECORD_AI_SYNTHETIC_MANIFEST", str(manifest_path))
    monkeypatch.setenv("AUTH_WORKERS", "1")

    active_conns = [0]

    def _on_checkout(*_args):
        active_conns[0] += 1

    def _on_checkin(*_args):
        active_conns[0] -= 1

    event.listen(engine, "checkout", _on_checkout)
    event.listen(engine, "checkin", _on_checkin)
    seen_checkedout: list[int] = []

    def fake_extract(self, doc):
        seen_checkedout.append(active_conns[0])
        return ExtractionResult(
            source="gemini",
            outcome="succeeded",
            pipeline_key="a" * 64,
            metadata={
                "provider": "gemini",
                "model": "gemini-3.5-flash-lite",
                "thinking_level": "minimal",
                "prompt_version": "extraction_v3",
                "parser_version": "1",
                "pipeline_version": "1",
                "schema_version": "1",
                "duration_ms": 120,
                "retry_count": 0,
                "attempted_at": datetime(2026, 12, 14, tzinfo=UTC).isoformat(),
            },
            groups={
                "symptoms": [
                    {
                        "value": "Ho khan keo dai 5 ngay",
                        "citation": {
                            "document_id": str(doc.document_id),
                            "page": 1,
                            "rect": {
                                "left": 0.1,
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

    monkeypatch.setattr(GeminiRealExtractionProvider, "extract", fake_extract)
    try:
        resp_first = send("owner", "POST", ext_url)
    finally:
        event.remove(engine, "checkout", _on_checkout)
        event.remove(engine, "checkin", _on_checkin)
    assert resp_first.status_code == 200, resp_first.text
    first = resp_first.json()
    assert seen_checkedout == [0]
    assert first["source"] == "gemini"
    assert first["status"] == "succeeded"
    assert first["stale"] is False
    assert "configuration_changed" not in first
    assert first["provenance"]["model"] == "gemini-3.5-flash-lite"
    assert first["last_attempt"]["status"] == "succeeded"

    # Subsequent failure (triggered on stale pipeline_key) preserves previous
    # terminal groups and records last_attempt.
    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "medium")

    def fail_timeout(self, _doc):
        raise ExtractionTimeoutError("deadline exceeded")

    monkeypatch.setattr(GeminiRealExtractionProvider, "extract", fail_timeout)
    expect(send("owner", "POST", ext_url), 503, "EXTRACTION_TIMEOUT")

    after_fail = expect(send("owner", "GET", ext_url), 200).json()
    assert after_fail["status"] == "succeeded"
    assert after_fail["source"] == "gemini"
    assert after_fail["stale"] is True
    assert after_fail["groups"] == first["groups"]
    assert after_fail["last_attempt"]["status"] == "failed"
    assert after_fail["last_attempt"]["error_code"] == "EXTRACTION_TIMEOUT"

    # Switching configured provider back to mock flags configuration_changed.
    monkeypatch.setenv("MEDICAL_RECORD_AI_PROVIDER", "mock")
    switched = expect(send("owner", "GET", ext_url), 200).json()
    assert switched["source"] == "gemini"
    assert switched["configured_source"] == "mock"
    assert switched["configuration_changed"] is True
    assert switched["stale"] is False

    # Error mappings under Gemini mode.
    monkeypatch.setenv("MEDICAL_RECORD_AI_PROVIDER", "gemini")
    for exc_cls, code, detail in (
        (ExtractionQuotaError, 503, "EXTRACTION_QUOTA"),
        (UnsupportedDocumentError, 422, "UNSUPPORTED_DOCUMENT"),
        (UnverifiedSourceError, 500, "UNVERIFIED_SOURCE"),
    ):

        def _raiser(self, _doc, _cls=exc_cls):
            raise _cls("boom")

        monkeypatch.setattr(GeminiRealExtractionProvider, "extract", _raiser)
        expect(send("owner", "POST", ext_url), code, detail)

    # Multi-worker guard.
    monkeypatch.setenv("AUTH_WORKERS", "2")
    expect(send("owner", "POST", ext_url), 503, "EXTRACTION_CONFIG")
    monkeypatch.setenv("AUTH_WORKERS", "1")

    # Non-allowlisted PDF is rejected with 403 EXTRACTION_NOT_ALLOWED.
    _, path2 = _create(send, "owner")
    doc_non_synth = expect(_upload(send, path2, pdf_bytes(1)), 201).json()
    expect(
        send("owner", "POST", f"{path2}/documents/{doc_non_synth['id']}/extraction"),
        403,
        "EXTRACTION_NOT_ALLOWED",
    )


def test_gemini_concurrent_busy_and_stale_digest(scenario, root, monkeypatch):
    from datetime import UTC, datetime
    from threading import Event

    from app.modules.extraction.provider import GeminiRealExtractionProvider

    engine, users, send, _ = scenario
    primary_pdf = (_RUNTIME_FIXTURES / "synthetic_case_primary.pdf").read_bytes()
    _, path = _create(send, "owner")
    expect(send("owner", "PUT", f"{path}/members/{users['staff']}"), 204)
    doc = expect(_upload(send, path, primary_pdf), 201).json()
    ext_url = f"{path}/documents/{doc['id']}/extraction"

    manifest_path = root / "synthetic_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": 1,
                "documents": [
                    {
                        "sha256": hashlib.sha256(primary_pdf).hexdigest(),
                        "synthetic_confirmed": True,
                        "cloud_approved": True,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("MEDICAL_RECORD_AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-key-do-not-use")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "low")
    monkeypatch.setenv("MEDICAL_RECORD_AI_SYNTHETIC_MANIFEST", str(manifest_path))
    monkeypatch.setenv("AUTH_WORKERS", "1")

    entered = Event()
    release = Event()

    def slow_extract(self, document):
        entered.set()
        assert release.wait(timeout=5.0)
        return ExtractionResult(
            source="gemini",
            outcome="succeeded",
            pipeline_key="b" * 64,
            metadata={
                "provider": "gemini",
                "model": "gemini-3.5-flash-lite",
                "thinking_level": "minimal",
                "prompt_version": "extraction_v3",
                "parser_version": "1",
                "pipeline_version": "1",
                "schema_version": "1",
                "duration_ms": 50,
                "retry_count": 0,
                "attempted_at": datetime(2026, 12, 14, tzinfo=UTC).isoformat(),
            },
            groups=service._empty_groups(),
        )

    monkeypatch.setattr(GeminiRealExtractionProvider, "extract", slow_extract)

    def first_call():
        return send("owner", "POST", ext_url)

    def second_call():
        assert entered.wait(timeout=5.0)
        try:
            return send("staff", "POST", ext_url)
        finally:
            release.set()

    responses = simultaneous(first_call, second_call)
    statuses = sorted(r.status_code for r in responses)
    assert statuses == [200, 409]
    busy = [r for r in responses if r.status_code == 409][0]
    expect(busy, 409, "EXTRACTION_BUSY")

    # Concurrent document digest change during inference -> 409 EXTRACTION_STALE.
    def mutating_extract(self, document):
        with engine.begin() as conn:
            conn.execute(
                service._DOCUMENTS.update()
                .where(service._DOCUMENTS.c.id == document.document_id)
                .values(content_sha256="f" * 64)
            )
        return ExtractionResult(
            source="gemini",
            outcome="succeeded",
            pipeline_key="c" * 64,
            metadata={
                "provider": "gemini",
                "model": "gemini-3.5-flash-lite",
                "thinking_level": "minimal",
                "prompt_version": "extraction_v3",
                "parser_version": "1",
                "pipeline_version": "1",
                "schema_version": "1",
                "duration_ms": 10,
                "retry_count": 0,
                "attempted_at": datetime(2026, 12, 14, tzinfo=UTC).isoformat(),
            },
            groups=service._empty_groups(),
        )

    # Change thinking level so pipeline_key is stale and re-extraction runs,
    # then mutate document digest during inference -> 409 EXTRACTION_STALE.
    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "medium")
    monkeypatch.setattr(GeminiRealExtractionProvider, "extract", mutating_extract)
    expect(send("owner", "POST", ext_url), 409, "EXTRACTION_STALE")


def test_gemini_real_provider_maps_unsupported_and_not_approved_from_pipeline(
    scenario, root, monkeypatch
):
    from app.core.extraction_config import DocumentNotApproved
    from app.modules.extraction.real_ai.pipeline import ExtractionPipeline

    engine, _, send, _ = scenario

    # 1. Image-dominated / empty-text PDF passes allowlist, then real ExtractionPipeline
    # raises UnsupportedDocument -> 422 UNSUPPORTED_DOCUMENT through the router/service.
    blank_pdf = pdf_bytes(1)
    _, path1 = _create(send, "owner")
    doc1 = expect(_upload(send, path1, blank_pdf), 201).json()
    ext_url1 = f"{path1}/documents/{doc1['id']}/extraction"

    primary_pdf = (_RUNTIME_FIXTURES / "synthetic_case_primary.pdf").read_bytes()
    _, path2 = _create(send, "owner")
    doc2 = expect(_upload(send, path2, primary_pdf), 201).json()
    ext_url2 = f"{path2}/documents/{doc2['id']}/extraction"

    manifest_path = root / "synthetic_manifest_rev001.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": 1,
                "documents": [
                    {
                        "sha256": hashlib.sha256(blank_pdf).hexdigest(),
                        "synthetic_confirmed": True,
                        "cloud_approved": True,
                    },
                    {
                        "sha256": hashlib.sha256(primary_pdf).hexdigest(),
                        "synthetic_confirmed": True,
                        "cloud_approved": True,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("MEDICAL_RECORD_AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-key-do-not-use")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "low")
    monkeypatch.setenv("MEDICAL_RECORD_AI_SYNTHETIC_MANIFEST", str(manifest_path))

    expect(send("owner", "POST", ext_url1), 422, "UNSUPPORTED_DOCUMENT")

    # 2. DocumentNotApproved raised inside pipeline.run (e.g. manifest revoked during
    # _extract_prepared) maps to 403 EXTRACTION_NOT_ALLOWED without writing a failed row.
    async def _raise_not_approved(self, *_args, **_kwargs):
        raise DocumentNotApproved("manifest revoked mid-flight")

    monkeypatch.setattr(ExtractionPipeline, "run", _raise_not_approved)
    expect(send("owner", "POST", ext_url2), 403, "EXTRACTION_NOT_ALLOWED")

    with engine.connect() as conn:
        row = conn.execute(
            select(MedicalExtraction).where(
                MedicalExtraction.document_id == UUID(doc2["id"])
            )
        ).one_or_none()
    assert row is None


def test_negated_fact_survives_http_reload_and_report(
    scenario, root, monkeypatch, gemini_transport
):
    from app.modules.reports.sources import _medical
    from tests.test_gemini_extraction import output, response

    engine, _, send, _ = scenario
    _, content, manifest, approval, requests, state = gemini_transport
    raw = output()
    raw["groups"]["symptoms"]["items"][0]["value"] = "sốt"
    raw["groups"]["symptoms"]["items"][0]["evidence"].append(
        {"block_id": "P1-B004", "quote": "Không sốt"}
    )
    state["body"] = response(json.dumps(raw))
    monkeypatch.setenv("MEDICAL_RECORD_AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    monkeypatch.setenv("GEMINI_MODEL", "configured-test-model")
    monkeypatch.setenv("MEDICAL_RECORD_AI_SYNTHETIC_MANIFEST", str(manifest))
    _, path = _create(send, "owner")
    doc = expect(_upload(send, path, content), 201).json()
    url = f"{path}/documents/{doc['id']}/extraction"
    posted = expect(send("owner", "POST", url), 200).json()
    saved = expect(send("owner", "GET", url), 200).json()
    assert saved["groups"] == posted["groups"]
    assert len(requests) == 1
    symptom = saved["groups"]["symptoms"][0]
    assert symptom["value"] == symptom["citation"]["source_text"] == "Không sốt"
    table = MedicalExtraction.__table__
    with engine.connect() as connection:
        row = (
            connection.execute(
                select(table).where(table.c.document_id == UUID(doc["id"]))
            )
            .mappings()
            .one()
        )
    assert row["groups"] == saved["groups"]
    snapshot = _medical(
        {
            "document_id": row["document_id"],
            "extraction_status": row["status"],
            "groups": row["groups"],
            "page_count": 2,
            "extraction_updated": row["updated_at"],
            "extraction_provider": row["source"],
            "extraction_pipeline_key": row["pipeline_key"],
            "document_digest": approval["sha256"],
        }
    )
    assert snapshot.facts[0].value == "Không sốt"
    assert snapshot.facts[0].citation.sourceText == "Không sốt"
    extra = snapshot.facts[0].additional_citations
    assert len(extra) == 1 and extra[0].sourceText == "Không sốt"
    assert extra[0].rect != snapshot.facts[0].citation.rect
    raw["groups"]["medications"] = {
        "status": "documented",
        "items": [
            {
                "value": "Amlodipine",
                "assertion": "present",
                "context": {"subject": None, "time": None, "dose": None},
                "evidence": [{"block_id": "P2-B004", "quote": "bad quote"}],
            }
        ],
    }
    state["body"] = response(json.dumps(raw))
    monkeypatch.setenv("GEMINI_MODEL", "configured-new-model")
    expect(send("owner", "POST", url), 500)
    latest = expect(send("owner", "GET", url), 200).json()
    assert latest["groups"] == saved["groups"]
    assert latest["last_attempt"]["status"] == "failed"
    partial = latest["last_attempt"]["partial"]
    assert partial["group_status"]["medications"] == "unverified"
    assert partial["group_status"]["allergies"] == "not_mentioned"
    assert partial["groups"]["symptoms"] == saved["groups"]["symptoms"]
    assert not partial["groups"]["medications"]


def test_fr17_partial_preserves_success_and_metadata(
    scenario, root, monkeypatch, gemini_transport
):
    from app.modules.reports.sources import _medical
    from tests.test_gemini_extraction import output, response
    from tests.test_grounded_pipeline import _item

    engine, _, send, _ = scenario
    _, content, manifest, approval, requests, state = gemini_transport
    for k, v in {
        "MT1_FR17": "1",
        "MEDICAL_RECORD_AI_PROVIDER": "gemini",
        "GEMINI_API_KEY": "fake-test-key",
        "GEMINI_MODEL": "configured-test-model",
        "MEDICAL_RECORD_AI_SYNTHETIC_MANIFEST": str(manifest),
    }.items():
        monkeypatch.setenv(k, v)
    _, path = _create(send, "owner")
    doc = expect(_upload(send, path, content), 201).json()
    url = f"{path}/documents/{doc['id']}/extraction"
    raw = output()
    items = raw["groups"]["symptoms"]["items"]
    items[0]["value"] = "sốt"
    items.append(_item("sốt", "P1-B004", "Không sốt", "negated"))
    state["body"] = response(json.dumps(raw))
    saved = expect(send("owner", "POST", url), 200).json()
    assert saved["provenance"]["prompt_version"] == "extraction_v5_1"
    (symptom,) = saved["groups"]["symptoms"]
    assert symptom["metadata"]["assertion"] == "negated"
    assert len(symptom["additional_citations"]) == 1
    assert symptom["value"] == "Không sốt"
    assert expect(send("owner", "GET", url), 200).json()["groups"] == saved["groups"]
    monkeypatch.setenv("GEMINI_MODEL", "configured-new-model")
    items[:] = [
        _item("Ho khan", "P1-B002", "Ho khan"),
        _item("Sai", "P1-B003", "Không sốt"),
    ]
    state["body"] = response(json.dumps(raw))
    expect(send("owner", "POST", url), 500)
    latest = expect(send("owner", "GET", url), 200).json()
    assert latest["groups"] == saved["groups"]
    partial = latest["last_attempt"]["partial"]
    assert partial["group_status"]["symptoms"] == "partial"
    assert [i["value"] for i in partial["groups"]["symptoms"]] == ["Ho khan"]
    assert len(requests) == 2
    table = MedicalExtraction.__table__
    with engine.connect() as connection:
        row = (
            connection.execute(
                select(table).where(table.c.document_id == UUID(doc["id"]))
            )
            .mappings()
            .one()
        )
    snapshot = _medical(
        {
            "document_id": row["document_id"],
            "extraction_status": row["status"],
            "groups": row["groups"],
            "page_count": 2,
            "extraction_updated": row["updated_at"],
            "extraction_provider": row["source"],
            "extraction_pipeline_key": row["pipeline_key"],
            "document_digest": approval["sha256"],
        }
    )
    (fact,) = snapshot.facts
    assert fact.value == "Không sốt" and fact.metadata.assertion == "negated"
    assert len(fact.additional_citations) == 1
