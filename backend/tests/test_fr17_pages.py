"""Offline page recovery with generated PDFs and deterministic OCR responses."""

from threading import Event

import pytest
from starlette.exceptions import HTTPException

from app.modules.extraction.real_ai import ocr, parse_pdf, pdf_parser
from app.modules.extraction.real_ai.extraction_schema import Evidence
from app.modules.extraction.real_ai.grounding import GroundingError, ground_evidence
from tests.test_gemini_extraction import TSV, _item, raw
from tests.test_real_ai import history, medicines, pdf, scan


@pytest.fixture
def recover(monkeypatch):
    monkeypatch.delenv("MT1_OCR", raising=False)
    from app.modules.extraction.real_ai.page_recovery import recover

    return recover


def last(c):
    c.drawString(30, 450, "Ho")


@pytest.mark.parametrize("size", [1, 2, 5, 10, 20])
def test_original_numbers(recover, size):
    data = pdf(*([history] * (size - 1)), last)
    result = recover(data)
    assert result.status == "READABLE"
    assert result.document == parse_pdf(data)
    for n in {1, (size + 1) // 2, size}:
        b = result.document.pages[n - 1].blocks[0]
        assert (
            ground_evidence(result.document, Evidence(block_id=b.id, quote=b.text)).page
            == n
        )


def test_failed_scan_does_not_hide_last_page(recover):
    result = recover(pdf(history, scan, last))
    assert result.status == "PARTIAL"
    assert [s.quality for s in result.states] == ["GOOD", "UNREADABLE", "GOOD"]
    assert result.document.pages[1].blocks == ()
    fields = result.review(raw("symptoms", _item("Ho", "P3-B001", "Ho")))
    assert fields["symptoms"]["status"] == "PARTIAL"
    assert fields["symptoms"]["accepted"][0][1][0].page == 3
    assert fields["allergies"]["status"] == "UNVERIFIED"


def test_blank_missing_and_broken(recover):
    def blank(c):
        pass

    result = recover(pdf(history, blank, last))
    assert result.status == "READABLE" and result.states[1].quality == "BLANK"
    assert recover(pdf(last), missing=True).status == "PARTIAL"
    for draw in (blank, scan):
        result = recover(pdf(draw))
        assert result.status == "UNSUPPORTED"
        with pytest.raises(ValueError, match="No readable"):
            result.review("{}")
    with pytest.raises(HTTPException) as exc:
        recover(b"invalid")
    assert (exc.value.status_code, exc.value.detail) == (422, "INVALID_PDF")
    with pytest.raises(HTTPException) as exc:
        recover(b"%PDF-" + bytes(10 * 1024 * 1024))
    assert (exc.value.status_code, exc.value.detail) == (413, "PDF_TOO_LARGE")


def test_complex_table_and_fallback(recover, monkeypatch):
    def overflow(c):
        medicines(c)
        c.drawString(176, 410, "Across")

    data = pdf(medicines, overflow, last)
    result = recover(data)
    assert result.states[1].quality == "UNREADABLE"
    assert result.document.pages[0].blocks[0].table == 1
    assert "P3-B001" in result.document.index
    monkeypatch.setenv("MT1_OCR", "tesseract-vie")
    monkeypatch.setattr(ocr, "recognize", lambda image: TSV)
    result = recover(data)
    assert result.states[1].quality == "DEGRADED"
    assert result.document.index["P2-B001"].source_type == "ocr"
    assert result.document.index["P3-B001"].source_type == "native"


@pytest.mark.parametrize(
    ("word", "quote"),
    [("khan,", "kha"), ("0,5", "5"), ("5,", "5"), ("-5", "5"), ("Ho,Ho", "Ho")],
)
def test_ocr_quote_still_rejects_cut_words_numbers_and_ambiguous_matches(
    recover, monkeypatch, word, quote
):
    monkeypatch.setenv("MT1_OCR", "tesseract-vie")
    monkeypatch.setattr(
        ocr, "recognize", lambda _: TSV + f"5\t1\t1\t1\t160\t100\t90\t40\t90\t{word}\n"
    )
    doc = recover(pdf(scan)).document
    with pytest.raises(GroundingError, match="Quote cuts|Ambiguous"):
        ground_evidence(doc, Evidence(block_id="P1-B001", quote=quote))


def test_same_page_sources(recover, monkeypatch):
    def hybrid(c):
        scan(c)
        last(c)

    data = pdf(hybrid)
    result = recover(data)
    assert result.status == "PARTIAL" and len(result.document.index) == 1
    monkeypatch.setenv("MT1_OCR", "tesseract-vie")
    monkeypatch.setattr(
        ocr, "recognize", lambda image: TSV + "5\t1\t1\t2\t100\t500\t90\t40\t90\tHen\n"
    )
    result = recover(data)
    blocks = result.document.pages[0].blocks
    assert [(b.text, b.source_type) for b in blocks] == [
        ("Ho", "native"),
        ("Hen", "ocr"),
    ]
    assert result.status == "PARTIAL"


def test_limits(recover, monkeypatch):
    monkeypatch.setenv("MT1_OCR", "tesseract-vie")
    monkeypatch.setattr(ocr, "recognize", lambda image: pytest.fail("No budget"))
    result = recover(pdf(scan, last), seconds=5)
    assert result.states[0].reason == "OCR_BUDGET"
    assert result.status == "PARTIAL"
    monkeypatch.setattr(pdf_parser, "MAX_DOCUMENT_CHARS", 2)
    result = recover(pdf(last, last))
    assert result.states[1].reason == "TEXT_BUDGET"
    assert result.status == "PARTIAL"
    with pytest.raises(TimeoutError):
        recover(pdf(last), seconds=0)
    stop = Event()
    stop.set()
    token = pdf_parser.cancel_parse.set(stop)
    try:
        with pytest.raises(TimeoutError):
            recover(pdf(last))
    finally:
        pdf_parser.cancel_parse.reset(token)
