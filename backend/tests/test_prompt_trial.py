import io
import json
from pathlib import Path
from uuid import uuid4

import pdfplumber
import pytest
from pydantic import ValidationError

from app.core.extraction_config import ExtractionConfig
from app.modules.extraction.real_ai.gemini_provider import _PROMPT
from tests.test_gemini_extraction import setup

__all__ = ["setup"]


@pytest.fixture
def trial(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).parents[2] / "research/medical_record/scripts")
    )
    import compare_prompt

    return compare_prompt


def test_input(trial, setup):
    from prompt_trial import run_trial

    provider, data, manifest, _, requests, _ = setup
    result = run_trial(
        ExtractionConfig(
            "gemini", provider._key, provider._model, manifest, thinking_level="low"
        ),
        data,
    )
    assert result["request_count"] == 1
    payload = json.loads(requests[0].content)
    assert provider.prompt_path == _PROMPT
    assert (
        payload["systemInstruction"]["parts"][0]["text"].strip()
        == trial.PROMPT.read_text(encoding="utf8").strip()
    )
    assert payload["generationConfig"]["responseJsonSchema"]
    pages = json.loads(payload["contents"][0]["parts"][0]["text"])["pages"]
    assert [p["page"] for p in pages] == [1, 2]
    blocks = [x for p in pages for x in p["blocks"]]
    assert [(x["block_id"], x["text"]) for x in blocks] == [
        (x.id, x.text) for p in trial.b.parse_pdf(data).pages for x in p.blocks
    ]
    assert len({x["block_id"] for x in blocks}) == len(blocks)
    assert all(
        set(x)
        <= {
            "block_id",
            "type",
            "text",
            "heading_id",
            "paragraph",
            "table",
            "row",
            "column",
        }
        for x in blocks
    )


@pytest.mark.parametrize("number", [5, 12, 15, 19])
def test_projection(trial, number):
    from prepare_dev import CASES, build

    data, gold = build(number, *CASES[number - 1])
    raw = trial.b.mock_response(f"DEV{number:03}")
    docid = uuid4()
    ((entry, fact),) = trial.project(trial.b.parse_pdf(data), raw, docid, "C+")
    assert entry.value == fact.value
    sources = [entry.citation, *entry.additional_citations]
    assert [c.source_text for c in sources] == [e["quote"] for e in gold[0]["evidence"]]
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for a, r in zip(
            sources, [fact.citation, *fact.additional_citations], strict=True
        ):
            assert a.document_id == r.documentId == docid
            assert a.source_text == r.sourceText and a.page == r.page == 1
            assert a.rect.model_dump() == r.rect.model_dump()
            page = pdf.pages[a.page - 1]
            rect = a.rect
            words = [
                w["text"]
                for w in page.extract_words()
                if rect.left <= (w["x0"] + w["x1"]) / 2 / page.width <= rect.right
                and rect.top
                <= (w["top"] + w["bottom"]) / 2 / page.height
                <= rect.bottom
            ]
            assert " ".join(words) == a.source_text
    if number == 5:
        assert entry.value == "Không sốt"
        trial.ExtractedItem.model_validate(entry.model_dump(exclude_defaults=True))
        trial.MedicalFact.model_validate(fact.model_dump(exclude_defaults=True))
    else:
        assert (
            trial.ExtractedItem.model_validate(entry.model_dump()).additional_citations
            == entry.additional_citations
        )
        assert (
            trial.MedicalFact.model_validate(fact.model_dump()).additional_citations
            == fact.additional_citations
        )
        with pytest.raises(ValidationError):
            trial.ExtractedItem.model_validate(entry.model_dump() | {"forged": True})
        with pytest.raises(ValidationError):
            trial.MedicalFact.model_validate(
                fact.model_dump()
                | {
                    "additional_citations": [
                        fact.citation.model_dump() | {"documentId": uuid4()}
                    ]
                }
            )


@pytest.mark.parametrize("other", ["08:30", "09:30"])
def test_cross_page(trial, other):
    from prepare_dev import build

    lines = ["Bệnh nhân 08:30 có sốt", f"Bệnh nhân {other} không sốt"]
    doc = trial.b.parse_pdf(build(4, "text", lines, [])[0])
    data = json.loads(trial.b.mock_response("DEV019"))
    item = data["groups"]["symptoms"]["items"][0]
    item["context"].update(subject="Bệnh nhân", time="08:30")
    item["evidence"] = [
        {"block_id": f"P{i}-B001", "quote": line} for i, line in enumerate(lines, 1)
    ]
    if other == "08:30":
        ((_, fact),) = trial.project(doc, json.dumps(data), uuid4(), "C+")
        assert [fact.citation.page, fact.additional_citations[0].page] == [1, 2]
    else:
        with pytest.raises(ValueError):
            trial.project(doc, json.dumps(data), uuid4(), "C+")


def test_replay(trial):
    events = [
        {"stage": "response", "schema": "accepted", "raw_text": x}
        for x in ("full", "repair")
    ]
    assert trial.select({"events": events, "request_count": 2})[0] == "full"
    assert trial.select({"events": [], "request_count": 2})[1] == "provider_error"
    with pytest.raises(ValueError):
        trial.select({"events": events, "request_count": 1})
