import asyncio
import io
import json
import unicodedata
from dataclasses import asdict
from pathlib import Path
from threading import Event
from uuid import uuid4

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from starlette.exceptions import HTTPException

from app.modules.documents.validation import validate_pdf
from app.modules.extraction.real_ai import UnsupportedDocument, parse_pdf, pdf_parser
from app.modules.extraction.real_ai.extraction_schema import Evidence
from app.modules.extraction.real_ai.gemini_provider import (
    GeminiExtractionProvider,
    _structured_text,
)
from app.modules.extraction.real_ai.grounding import ground_evidence
from app.modules.extraction.router import Citation as ApiCitation
from app.modules.reports.schemas import Citation as ReportCitation

FONT = Path(__file__).parents[1] / "app/modules/reports/assets/NotoSans-Regular.ttf"


def pdf(*pages):
    pdfmetrics.registerFont(TTFont("ParserTest", str(FONT)))
    stream = io.BytesIO()
    canvas = Canvas(stream, pagesize=(400, 500), invariant=1)
    for draw in pages:
        canvas.setFont("ParserTest", 12)
        draw(canvas)
        canvas.showPage()
    canvas.save()
    return stream.getvalue()


def history(c):
    c.drawString(40, 380, "Không sốt")
    c.drawString(40, 450, "Triệu chứng:")
    c.drawString(40, 420, "Ho khan,  khó thở")
    c.drawString(40, 400, "Không sốt")


def medicines(c):
    c.grid([30, 180, 270, 380], [450, 420, 390, 360])
    for y, row in zip(
        [430, 400, 370],
        [
            ("Tên thuốc", "Liều", "Trạng thái"),
            ("Amlodipine", "5 mg", "Đang dùng"),
            ("Aspirin", "81 mg", "Đã ngừng"),
        ],
        strict=True,
    ):
        for x, text in zip([35, 185, 275], row, strict=True):
            c.drawString(x, y, text)


def test_parser_document_and_index():
    raw = pdf(history, medicines)
    doc = parse_pdf(raw)
    assert doc == parse_pdf(raw)
    assert len(doc.pages) == 2
    assert list(doc.index) == [f"P1-B{i:03}" for i in range(1, 5)] + [
        f"P2-B{i:03}" for i in range(1, 10)
    ]
    blocks = doc.pages[0].blocks
    assert [b.text for b in blocks] == [
        "Triệu chứng:",
        "Ho khan,  khó thở",
        "Không sốt",
        "Không sốt",
    ]
    assert blocks[0].kind == "heading"
    assert blocks[1].heading_id == blocks[0].id
    assert [b.paragraph for b in blocks] == [None, 1, 1, 1]
    assert blocks[1].normalized == "Ho khan, khó thở"
    assert blocks[2].spans[0].rect.top < blocks[3].spans[0].rect.top
    with pytest.raises(KeyError):
        _ = doc.index["P3-B001"]
    for key, b in doc.index.items():
        assert b.id == key and b.page == int(key[1])
        assert "".join(b.text[s.start : s.end] for s in b.spans) == b.text
        assert len(b.origins) == len(b.normalized)
        assert b.source_spans(0, len(b.normalized)) == b.spans
        for s in b.spans:
            assert 0 <= s.rect.left < s.rect.right <= 1
            assert 0 <= s.rect.top < s.rect.bottom <= 1
    cells = {(b.table, b.row, b.column): b.text for b in doc.pages[1].blocks}
    assert len(cells) == 9
    assert [cells[1, 2, i] for i in (1, 2, 3)] == ["Amlodipine", "5 mg", "Đang dùng"]
    assert [cells[1, 3, i] for i in (1, 2, 3)] == ["Aspirin", "81 mg", "Đã ngừng"]


def test_parser_unicode_offsets():
    raw = unicodedata.normalize("NFD", "Dị ứng")
    b = parse_pdf(pdf(lambda c: c.drawString(40, 400, raw))).pages[0].blocks[0]
    assert b.text == raw
    assert b.normalized == "Dị ứng"
    spans = b.source_spans(3, 4)
    assert b.text[spans[0].start : spans[-1].end] == raw[4:7]
    with pytest.raises(ValueError):
        b.source_spans(-1, 1)


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_parser_viewport(rotation):
    page = PdfReader(io.BytesIO(pdf(history))).pages[0]
    page.cropbox.lower_left = (20, 30)
    page.cropbox.upper_right = (370, 480)
    page.rotate(rotation)
    writer = PdfWriter()
    writer.add_page(page)
    stream = io.BytesIO()
    writer.write(stream)
    result = parse_pdf(stream.getvalue()).pages[0]
    assert result.rotation == rotation
    assert result.blocks[0].text == "Triệu chứng:"
    r = result.blocks[0].spans[0].rect
    # First glyph starts at PDF x=40, baseline y=450.
    x, y = 20 / 350, 30 / 450
    px, py = {0: (x, y), 90: (1 - y, x), 180: (1 - x, 1 - y), 270: (y, 1 - x)}[rotation]
    assert r.left - 1e-6 <= px <= r.right + 1e-6
    assert r.top - 1e-6 <= py <= r.bottom + 1e-6


def scan(c):
    c.drawImage(ImageReader(Image.new("RGB", (30, 30), "white")), 0, 0, 400, 500)


@pytest.mark.parametrize(
    "draw",
    [
        scan,
        lambda c: (scan(c), c.drawString(20, 480, "Header")),
        lambda c: c.drawString(30, 450, "(cid:123)"),
        lambda c: (c.drawString(40, 420, "A"), c.drawString(300, 420, "B")),
    ],
)
def test_parser_unsupported(draw):
    with pytest.raises(UnsupportedDocument):
        parse_pdf(pdf(history, draw))


@pytest.mark.parametrize(
    "raw,code",
    [
        (b"broken", "INVALID_PDF"),
        (b"%PDF-1.7 broken", "INVALID_PDF"),
        (b"x" * (10 * 1024 * 1024 + 1), "PDF_TOO_LARGE"),
    ],
)
def test_parser_validation(raw, code):
    with pytest.raises(HTTPException) as exc:
        parse_pdf(raw)
    assert exc.value.detail == code


@pytest.mark.parametrize("count", [1, 2, 5, 10, 20])
def test_parser_preserves_late_page_sources(count):
    def draw(c):
        c.drawString(40, 420, f"Ho khan ngay {c.getPageNumber()}")

    document = parse_pdf(pdf(*([draw] * count)))
    payload = json.loads(_structured_text(document))["pages"]
    assert [page["page"] for page in payload] == list(range(1, count + 1))
    for number, page in enumerate(payload, 1):
        assert page["blocks"][0]["text"] == f"Ho khan ngay {number}"
    for number in {1, (count + 1) // 2, count}:
        _assert_source(document, number)


def _assert_source(document, number):
    block = document.pages[number - 1].blocks[0]
    citation = ground_evidence(document, Evidence(block_id=block.id, quote=block.text))
    assert citation.page == number
    api = ApiCitation(
        document_id=uuid4(),
        page=citation.page,
        source_text=citation.source_text,
        rect=asdict(citation.spans[0].rect),
    )
    report = ReportCitation(
        documentId=api.document_id,
        page=api.page,
        sourceText=api.source_text,
        rect=api.rect.model_dump(),
    )
    assert report.page == number and report.sourceText == f"Ho khan ngay {number}"


def test_parser_geometric_space_and_real_space():
    def draw(c):
        c.drawString(40, 420, "Ho")
        c.drawString(62, 420, "khan")

    block = parse_pdf(pdf(draw)).pages[0].blocks[0]
    assert block.text == "Hokhan"
    assert block.normalized == "Ho khan"
    assert block.source_spans(2, 3) == ()
    assert block.source_spans(3, 4)[0].start == 2
    spaced = parse_pdf(pdf(history)).index["P1-B002"]
    start = spaced.normalized.index("khó")
    assert len(spaced.source_spans(start - 1, start)) == 2
    assert (
        spaced.source_spans(start, start + 1)[0].start == spaced.text.index("khó") == 10
    )


def test_parser_reuse_validation_one_layout_pass(monkeypatch):
    raw = pdf(history, medicines)
    validated = validate_pdf(raw)
    calls = []
    original = pdf_parser.pdfplumber.open

    def count(stream):
        calls.append(stream)
        return original(stream)

    monkeypatch.setattr(pdf_parser.pdfplumber, "open", count)
    monkeypatch.setattr(
        pdf_parser, "validate_pdf", lambda _: pytest.fail("revalidated")
    )
    doc = parse_pdf(raw, validated=validated)
    assert doc.index["P2-B004"].text == "Amlodipine"
    assert doc.index["P2-B006"].text == "Đang dùng"
    with pytest.raises(UnsupportedDocument, match="mismatch"):
        parse_pdf(raw[:-1] + b"X", validated=validated)
    assert len(calls) == 1


def test_parser_existing_rotated_fixture():
    path = (
        Path(__file__).parents[1]
        / "app/modules/extraction/fixtures/synthetic_case_rotated_crop.pdf"
    )
    result = parse_pdf(path.read_bytes())
    assert result.pages[0].rotation == 90
    assert result.pages[0].crop_box == (40, 40, 560, 760)
    assert len(result.index) == 3


def test_parser_clipped_text():
    page = PdfReader(io.BytesIO(pdf(history))).pages[0]
    page.cropbox.lower_left = (42, 0)
    writer = PdfWriter()
    writer.add_page(page)
    stream = io.BytesIO()
    writer.write(stream)
    with pytest.raises(UnsupportedDocument, match="clipped"):
        parse_pdf(stream.getvalue())


def test_parser_grid_overflow():
    def overflow(c):
        medicines(c)
        c.drawString(176, 410, "Across")

    with pytest.raises(UnsupportedDocument, match="cell boundary"):
        parse_pdf(pdf(overflow))


def test_parser_paragraph_and_heading():
    def draw(c):
        c.drawString(40, 450, "TIỀN SỬ")
        c.drawString(40, 425, "Dòng đầu")
        c.drawString(40, 410, "Dòng tiếp")
        c.drawString(40, 340, "Đoạn mới")

    blocks = parse_pdf(pdf(draw)).pages[0].blocks
    assert [b.paragraph for b in blocks] == [None, 1, 1, 2]
    assert blocks[0].kind == "heading" and blocks[0].text == "TIỀN SỬ"
    assert blocks[-1].heading_id == blocks[0].id


def test_parser_mock_compatibility():
    from uuid import UUID

    from app.modules.extraction.provider import (
        ExtractionDocument,
        MockExtractionProvider,
    )

    root = Path(__file__).parents[1] / "app/modules/extraction/fixtures"
    for content, expected in [
        ((root / "synthetic_case_primary.pdf").read_bytes(), "succeeded"),
        (pdf(history), "no_fixture"),
    ]:
        info = validate_pdf(content)
        parse_pdf(content, validated=info)
        result = MockExtractionProvider().extract(
            ExtractionDocument(
                UUID(int=1), info.content_sha256, info.page_count, content
            )
        )
        assert (result.source, result.outcome) == ("mock", expected)


def test_parser_running_markers_and_form_fields_with_exact_source():
    def form(canvas):
        canvas.drawString(30, 476, "HỒ SƠ NGHIÊN CỨU")
        canvas.drawString(330, 476, "TEST42")
        canvas.drawString(30, 400, "Mã hồ sơ: A1")
        canvas.drawString(238, 400, "Ngày nhận: 12/12")
        canvas.drawString(30, 365, "Khoa:")
        canvas.drawString(230, 365, "Nội tổng hợp")
        canvas.drawString(30, 22, "Mẫu nghiên cứu")
        canvas.drawString(320, 22, "Trang 1/2")

    doc = parse_pdf(pdf(form, medicines))
    assert [b.normalized for b in doc.pages[0].blocks] == [
        "HỒ SƠ NGHIÊN CỨU",
        "TEST42",
        "Mã hồ sơ: A1",
        "Ngày nhận: 12/12",
        "Khoa: Nội tổng hợp",
        "Mẫu nghiên cứu",
        "Trang 1/2",
    ]
    label = doc.index["P1-B005"]
    assert label.text == "Khoa:Nội tổng hợp"
    assert label.source_spans(5, 6) == ()
    assert label.spans[4].rect.right < label.spans[5].rect.left
    assert doc.index["P2-B004"].table == doc.index["P2-B006"].table
    assert doc.index["P2-B004"].row == doc.index["P2-B006"].row


def test_wide_gaps_keep_independent_sources_across_page():
    def spaced(c):
        for y, left, right in [
            (475, "BỆNH ÁN", "KIỂM THỬ"),
            (260, "Không sốt", "Ho khan"),
            (20, "Bản điện tử", "Trang 2 / 2"),
        ]:
            c.drawString(30, y, left)
            c.drawString(240, y, right)

    page = parse_pdf(pdf(history, spaced)).pages[1]
    assert [b.normalized for b in page.blocks] == [
        "BỆNH ÁN",
        "KIỂM THỬ",
        "Không sốt",
        "Ho khan",
        "Bản điện tử",
        "Trang 2 / 2",
    ]
    left, right = page.blocks[2:4]
    assert left.page == right.page == 2
    assert left.paragraph != right.paragraph
    assert left.heading_id is right.heading_id is None
    assert left.spans[-1].rect.right < right.spans[0].rect.left


def test_parser_independent_columns_and_borderless_grid_stay_unsupported():
    def columns(canvas):
        for y in (450, 430, 410):
            canvas.drawString(30, y, "Đoạn bên trái")
            canvas.drawString(245, y, "Đoạn bên phải")

    def unruled(canvas):
        for y, values in ((450, ("Tên thuốc", "Liều")), (425, ("Amlodipine", "5 mg"))):
            for x, text in zip((30, 245), values, strict=True):
                canvas.drawString(x, y, text)

    for draw in (columns, unruled):
        with pytest.raises(UnsupportedDocument, match="Ambiguous columns"):
            parse_pdf(pdf(draw))


def test_blank_pages_keep_original_numbers():
    def blank(c):
        return None

    assert not parse_pdf(pdf(history, blank)).pages[1].blocks
    assert parse_pdf(pdf(blank, history)).pages[1].blocks[0].id == "P2-B001"
    with pytest.raises(UnsupportedDocument):
        parse_pdf(pdf(blank))


def test_over_budget_last_page_rejects_entire_document(monkeypatch):
    def draw(c):
        c.drawString(40, 420, "ABCDEFGH")

    raw = pdf(draw, draw, draw)
    assert validate_pdf(raw).page_count == 3
    monkeypatch.setattr(pdf_parser, "MAX_DOCUMENT_CHARS", 16)
    with pytest.raises(UnsupportedDocument, match="Document text limit"):
        parse_pdf(raw)


def test_cancelled_worker_stops_before_next_page(monkeypatch):
    raw = pdf(history, history, history)
    first = Event()
    release = Event()
    visited = []
    original = pdf_parser._page

    def pause(page, remaining):
        visited.append(page.page_number)
        first.set()
        release.wait()
        return original(page, remaining)

    class Local:
        def _prepare(self, content, validated):
            return parse_pdf(content, validated=validated)

    async def cancel():
        task = asyncio.create_task(
            GeminiExtractionProvider.prepare_document(Local(), raw, None)
        )
        try:
            while not first.is_set():
                if task.done():
                    await task
                    pytest.fail("Parser ended before the first page")
                await asyncio.sleep(0.01)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            release.set()

    monkeypatch.setattr(pdf_parser, "_page", pause)
    asyncio.run(cancel())
    assert visited == [1]
