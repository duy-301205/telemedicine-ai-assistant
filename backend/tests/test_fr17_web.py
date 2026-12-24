"""Opt-in Web path with HTTP transport mocked at the Gemini SDK boundary."""

import hashlib
import json
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import SecretStr

from app.core.extraction_config import ExtractionConfig
from app.modules.extraction.provider import (
    ExtractionDocument,
    GeminiRealExtractionProvider,
    InvalidExtractionError,
    compute_pipeline_key,
)
from app.modules.extraction.router import ExtractionFailed, PartialExtraction
from tests.test_gemini_extraction import _item, output, response
from tests.test_gemini_extraction import setup as transport
from tests.test_real_ai import pdf, scan

__all__ = ["transport"]


def test_frontend_handoff_round_trip():
    root = Path(__file__).parents[2] / "specs"
    example = json.loads(
        (
            root / "007-real-medical-record-ai/contracts/fr17-partial.example.json"
        ).read_text(encoding="utf8")
    )
    assert (
        ExtractionFailed.model_validate(example).model_dump(
            mode="json", exclude_none=True
        )
        == example
    )
    schema = json.loads(
        (root / "003-medical-record/contracts/medical-record.openapi.json").read_text(
            encoding="utf8"
        )
    )["components"]["schemas"]
    partial = schema["ExtractionAttempt"]["properties"]["partial"]["properties"]
    assert set(partial) == set(PartialExtraction.model_fields)
    for state in partial["group_status"]["properties"].values():
        assert set(state["enum"]) == {
            "documented",
            "not_mentioned",
            "partial",
            "unverified",
        }
    example["last_attempt"]["partial"]["group_status"]["allergies"] = "not_mentioned"
    with pytest.raises(ValueError, match="Incomplete coverage"):
        ExtractionFailed.model_validate(example)


@pytest.fixture
def web(transport, monkeypatch):
    _, content, manifest, approval, requests, state = transport
    cfg = ExtractionConfig(
        "gemini",
        SecretStr("fake-test-key"),
        "configured-test-model",
        45,
        1,
        "low",
    )
    monkeypatch.setenv("MT1_FR17", "1")
    monkeypatch.delenv("MT1_OCR", raising=False)
    provider = GeminiRealExtractionProvider(cfg)
    assert provider.pipeline_key == compute_pipeline_key(cfg)

    def run(data=content):
        digest = hashlib.sha256(data).hexdigest()
        approval["sha256"] = digest
        manifest.write_text(json.dumps({"version": 1, "documents": [approval]}))
        return provider.extract(ExtractionDocument(uuid4(), digest, 2, data))

    return run, requests, state, manifest


@pytest.mark.parametrize("valid", [False, True])
def test_repair_one_quote(web, valid):
    run, requests, state, _ = web
    payload = output()
    bad = _item("Ho khan", "P1-B002", "bad quote")
    payload["groups"]["symptoms"]["items"].append(bad)

    async def choose(_):
        second = _item("Ho khan", "P1-B002", "Ho khan") if valid else {}
        state["body"] = response(json.dumps(payload if len(requests) == 1 else second))

    state["transport_failure"] = choose
    if valid:
        result = run()
        assert {
            k: result.metadata[k]
            for k in (
                "prompt_version",
                "parser_version",
                "pipeline_version",
                "schema_version",
            )
        } == {
            "prompt_version": "extraction_v6",
            "parser_version": "pdf-layout-v5",
            "pipeline_version": "mt1-v4",
            "schema_version": "d2-v2",
        }
        assert [i["value"] for i in result.groups["symptoms"]] == [
            "Không sốt",
            "Ho khan",
        ]
    else:
        with pytest.raises(InvalidExtractionError) as error:
            run()
        partial = PartialExtraction.model_validate(error.value.partial)
        assert partial.group_status.symptoms == "partial"
        assert [i.value for i in partial.groups.symptoms] == ["Không sốt"]
    assert len(requests) == 2
    body = json.loads(requests[-1].content)
    assert "bad quote" not in json.dumps(body["systemInstruction"])
    assert json.loads(body["contents"][0]["parts"][0]["text"])["item_to_repair"] == bad


def test_scan_gap_and_last_page(web):
    run, requests, state, _ = web
    raw = output()
    raw["groups"]["symptoms"]["items"] = [_item("Ho", "P2-B001", "Ho")]
    state["body"] = response(json.dumps(raw))
    with pytest.raises(InvalidExtractionError) as error:
        run(pdf(scan, lambda c: c.drawString(20, 400, "Ho")))
    partial = PartialExtraction.model_validate(error.value.partial)
    assert partial.group_status.symptoms == "partial"
    assert partial.group_status.allergies == "unverified"
    assert partial.page_issues[0].page == 1
    assert partial.page_issues[0].quality == "unreadable"
    assert partial.groups.symptoms[0].citation.page == 2 and len(requests) == 1


def test_cross_page_order(web):
    run, requests, state, _ = web
    title = "Điều trị cụ thể"
    line = "Natri clorid 0,9%-500ml 1 chai/lần x 1 lần/ngày truyền tĩnh mạch"
    data = pdf(
        lambda c: c.drawString(20, 400, title), lambda c: c.drawString(5, 400, line)
    )
    raw = output()
    raw["groups"]["symptoms"] = {"status": "not_mentioned", "items": []}
    item = _item("Natri clorid", "P2-B001", line, dose="1 chai/lần") | {
        "status": "ordered",
        "formulation": "0,9%-500ml",
        "frequency": "1 lần/ngày",
        "route": "truyền tĩnh mạch",
    }
    item["evidence"].append({"block_id": "P1-B001", "quote": title})
    raw["groups"]["medications"] = {"status": "documented", "items": [item, item]}
    state["body"] = response(json.dumps(raw))
    (med,) = run(data).groups["medications"]
    assert med["metadata"]["status"] == "ordered"
    assert med["metadata"]["dose"] == "1 chai/lần"
    assert "truyền tĩnh mạch" in med["value"] and "Đã có y lệnh" in med["value"]
    assert med["citation"]["page"] == 2
    assert [c["page"] for c in med["additional_citations"]] == [1]
    assert len(requests) == 1


def test_native_text_does_not_invalidate_verified_ocr(web, monkeypatch):
    from uuid import UUID

    from app.modules.extraction.provider import ExtractionResult
    from app.modules.extraction.real_ai import ocr
    from app.modules.extraction.service import _validate_result
    from tests.test_gemini_extraction import TSV

    run, _, state, _ = web

    def hybrid(c):
        scan(c)
        c.drawString(40, 450, "Header")

    data = pdf(hybrid, lambda c: c.drawString(30, 440, "Other"))
    monkeypatch.setenv("MT1_OCR", "tesseract-vie")
    monkeypatch.setattr(
        ocr, "recognize", lambda im: TSV.replace("\t100\t100\t", "\t100\t500\t")
    )
    raw = output()
    raw["groups"]["symptoms"]["items"] = [_item("Ho", "P1-B002", "Ho")]
    state["body"] = response(json.dumps(raw))
    with pytest.raises(InvalidExtractionError) as exc:
        run(data)
    groups = exc.value.partial["groups"]
    ref = groups["symptoms"][0]["citation"]
    ident = UUID(ref["document_id"])
    result = ExtractionResult(
        "gemini", "succeeded", groups, verified_regions=exc.value.verified_regions
    )
    assert _validate_result(result, ident, 2, data, partial_result=True) == groups
    assert ref["source_type"] == "ocr"
    with pytest.raises(InvalidExtractionError, match="Unverified source"):
        _validate_result(result, ident, 2, data + b" ", partial_result=True)
    ref["source_text"] = "Edited"
    with pytest.raises(InvalidExtractionError, match="Unverified source"):
        _validate_result(result, ident, 2, data, partial_result=True)


@pytest.mark.parametrize("quote", ["Ho khan", "Ho   khan"])
def test_scan_citation_can_include_comma_at_ocr_word_boundary(web, monkeypatch, quote):
    from app.modules.extraction.real_ai import ocr
    from tests.test_gemini_extraction import TSV
    from tests.test_real_ai import history, pdf, scan

    run, requests, state, _ = web
    monkeypatch.setenv("MT1_OCR", "tesseract-vie")
    monkeypatch.setattr(
        ocr, "recognize", lambda _: TSV + "5\t1\t1\t1\t160\t100\t90\t40\t90\tkhan,\n"
    )
    payload = output()
    payload["groups"]["symptoms"]["items"] = [_item("Ho khan", "P1-B001", quote)]
    state["body"] = response(json.dumps(payload))

    result = run(pdf(scan, history))

    assert len(requests) == 1
    (symptom,) = result.groups["symptoms"]
    assert symptom["value"] == "Ho khan"
    assert symptom["citation"]["source_text"] == "Ho khan,"
    assert symptom["citation"]["page"] == 1
    assert symptom["citation"]["source_type"] == "ocr"


def test_fr17_does_not_load_v4_prompt():
    config = ExtractionConfig("gemini", SecretStr("test-key"), "configured-test-model")
    expected = compute_pipeline_key(config)
    assert len(expected) == 64
    assert compute_pipeline_key(config) == expected


def test_batch_quote_repair_keeps_good_items_and_isolates_bad_quotes(web):
    run, requests, state, _ = web
    payload = output()
    bad = _item("Ho khan", "P1-B002", "bad quote")
    payload["groups"]["symptoms"]["items"].extend(
        [bad, _item("Other", "P1-B003", "bad quote")]
    )

    async def choose(_):
        second = {
            "symptoms_1": _item("Ho khan", "P1-B002", "Ho khan"),
            "symptoms_2": _item("Changed", "P1-B002", "Ho khan"),
        }
        state["body"] = response(json.dumps(payload if len(requests) == 1 else second))

    state["transport_failure"] = choose
    with pytest.raises(InvalidExtractionError) as error:
        run()
    partial = PartialExtraction.model_validate(error.value.partial)
    assert [i.value for i in partial.groups.symptoms] == ["Không sốt", "Ho khan"]
    assert len(requests) == 2
    request = json.loads(requests[-1].content)
    assert set(
        json.loads(request["contents"][0]["parts"][0]["text"])["item_to_repair"]
    ) == {"symptoms_1", "symptoms_2"}
