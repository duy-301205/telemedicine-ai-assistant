import io
import subprocess
from uuid import uuid4

import pytest
from pypdf import PdfReader, PdfWriter

from app.modules.extraction.provider import adapt_grounded_groups
from app.modules.extraction.real_ai import UnsupportedDocument, ocr, parse_pdf
from app.modules.extraction.real_ai.extraction_schema import Group
from app.modules.extraction.real_ai.pipeline import _ground_group
from app.modules.extraction.real_ai.validation import SemanticValidationError
from tests.test_grounded_pipeline import _item
from tests.test_real_ai import history, pdf, scan

TSV = "level\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\tconf\ttext\n5\t1\t1\t1\t100\t100\t50\t40\t90\tHo\n"


@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_hybrid(monkeypatch, angle):
    monkeypatch.setenv("MT1_OCR", "tesseract-vie")
    calls = []

    def read(image):
        calls.append(image.size)
        return TSV

    monkeypatch.setattr(ocr, "recognize", read)
    reader = PdfReader(io.BytesIO(pdf(history, scan)))
    writer = PdfWriter()
    writer.add_page(reader.pages[0])
    writer.add_page(reader.pages[1].rotate(angle))
    stream = io.BytesIO()
    writer.write(stream)
    doc = parse_pdf(stream.getvalue())
    assert len(calls) == 1 and doc.pages[0].blocks[0].source_type == "native"
    w, h = calls[0]
    group = Group(status="documented", items=[_item("Ho", "P2-B001", "Ho")])
    item = _ground_group(doc, "symptoms", group, "local")
    source = adapt_grounded_groups({"symptoms": item}, uuid4())["symptoms"][0][
        "citation"
    ]
    assert source["source_type"] == "ocr" and source["page"] == 2
    x, y = 125 / w, 120 / h
    px, py = {0: (x, y), 90: (1 - y, x), 180: (1 - x, 1 - y), 270: (y, 1 - x)}[angle]
    rect = source["rect"]
    assert rect["left"] < px < rect["right"] and rect["top"] < py < rect["bottom"]


def test_ocr_closed(monkeypatch):
    monkeypatch.setenv("MT1_OCR", "tesseract-vie")

    def fail(image):
        raise subprocess.TimeoutExpired("tesseract", 10)

    monkeypatch.setattr(ocr, "recognize", fail)
    with pytest.raises(UnsupportedDocument):
        parse_pdf(pdf(history, scan))
    for bad in ("", TSV.replace("100", "9000"), TSV.replace("90", "-1")):
        monkeypatch.setattr(ocr, "recognize", lambda image, raw=bad: raw)
        with pytest.raises(UnsupportedDocument):
            parse_pdf(pdf(scan))


@pytest.mark.parametrize(
    "subject,time,valid",
    [
        ("Bệnh nhân", "08:30", True),
        ("Mẹ", "08:30", False),
        ("Bệnh nhân", "09:30", False),
    ],
)
def test_context(subject, time, valid):
    lines = ["Bệnh nhân 08:30 có sốt", f"{subject} {time} không sốt"]
    doc = parse_pdf(
        pdf(*(lambda c, text=text: c.drawString(25, 450, text) for text in lines))
    )
    item = _item(
        "sốt", "P1-B001", lines[0], "conflicting", subject="Bệnh nhân", time="08:30"
    )
    item["evidence"].append({"block_id": "P2-B001", "quote": lines[1]})
    group = Group(status="documented", items=[item])
    if valid:
        result = _ground_group(doc, "symptoms", group, "local")
        entry = adapt_grounded_groups({"symptoms": result}, uuid4())["symptoms"][0]
        assert (
            entry["citation"]["page"] == 1
            and entry["additional_citations"][0]["page"] == 2
        )
    else:
        with pytest.raises(SemanticValidationError):
            _ground_group(doc, "symptoms", group, "local")


def test_report_keeps_all_regions():
    from app.modules.reports.generator import RuleBasedReportGenerator
    from app.modules.reports.schemas import MedicalFact, ReportContent, SourceSnapshot
    from tests.test_report_generator import (
        _make_citation,
        _make_medical_snapshot,
        _make_xray_snapshot,
    )

    doc = uuid4()
    first = _make_citation(doc, 1, "Bệnh nhân 08:30 có sốt")
    second = _make_citation(doc, 2, "Bệnh nhân 08:30 không sốt").model_copy(
        update={"sourceType": "ocr"}
    )
    fact = MedicalFact(
        group="symptoms",
        value="Mâu thuẫn: sốt (Bệnh nhân, 08:30)",
        citation=first,
        additional_citations=[second],
    )
    snapshot = SourceSnapshot(
        caseId=uuid4(),
        schemaVersion=1,
        medicalRecord=_make_medical_snapshot("valid", document_id=doc, facts=[fact]),
        xray=_make_xray_snapshot("missing"),
    )
    result = RuleBasedReportGenerator().generate(snapshot)
    content = ReportContent.model_validate_json(result.model_dump_json())
    assert [e.citation for e in content.evidence] == [first, second]
    assert content.statements[0].evidenceIds == [e.id for e in content.evidence]
    assert content.statements[0].text.endswith(fact.value)


def test_ocr_pixel_limit(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setenv("MT1_OCR", "tesseract-vie")
    page = SimpleNamespace(width=900, height=900, mediabox=(0, 0, 900, 900))
    with pytest.raises(ValueError, match="viewport"):
        ocr.scan_page(page, 0, page.mediabox, 40_000, None)


def test_partial_contract_fails_closed():
    from pydantic import ValidationError

    from app.modules.extraction.router import ExtractionAttempt, ExtractionGroups

    groups = {name: [] for name in ExtractionGroups.model_fields}
    groups["symptoms"] = [
        {
            "value": "Ho",
            "citation": {
                "document_id": uuid4(),
                "source_text": "Ho",
                "page": 1,
                "rect": {"left": 0.1, "top": 0.1, "right": 0.2, "bottom": 0.2},
            },
        }
    ]
    statuses = dict.fromkeys(groups, "not_mentioned") | {
        "symptoms": "documented",
        "allergies": "unverified",
    }
    partial = {"groups": groups, "group_status": statuses}
    attempt = {
        "source": "gemini",
        "status": "failed",
        "error_code": "UNVERIFIED_SOURCE",
        "pipeline_key": None,
        "model": None,
        "prompt_version": None,
        "attempted_at": "2026-12-18T00:00:00Z",
        "partial": partial,
    }
    assert (
        ExtractionAttempt.model_validate(attempt).model_dump()["partial"][
            "group_status"
        ]
        == statuses
    )
    for changes in (
        {"status": "succeeded"},
        {"source": "mock"},
        {"error_code": "EXTRACTION_TIMEOUT"},
    ):
        with pytest.raises(ValidationError):
            ExtractionAttempt.model_validate(attempt | changes)
    for bad in (
        statuses | {"symptoms": "unverified"},
        statuses | {"unknown": "documented"},
        statuses | {"allergies": "not_mentioned"},
        {k: v for k, v in statuses.items() if k != "test_times"},
    ):
        with pytest.raises(ValidationError):
            ExtractionAttempt.model_validate(
                attempt | {"partial": partial | {"group_status": bad}}
            )
