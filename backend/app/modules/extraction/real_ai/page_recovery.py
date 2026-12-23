"""FR17 page recovery. No Web provider or publication path."""

import io
import os
import time
from dataclasses import dataclass, replace

import pdfplumber

from app.modules.documents.validation import validate_pdf
from app.modules.extraction.real_ai import pdf_parser as parser
from app.modules.extraction.real_ai.document_schema import DocumentPage, ParsedDocument

from .item_validation import evaluate


@dataclass(frozen=True)
class PageState:
    quality: str
    reason: str
    native_ms: int = 0
    ocr_ms: int = 0


@dataclass(frozen=True)
class Recovery:
    document: ParsedDocument
    states: tuple[PageState, ...]
    missing: bool

    @property
    def status(self):
        if not self.document.index:
            return "UNSUPPORTED"
        if self.missing or any(s.quality not in ("GOOD", "BLANK") for s in self.states):
            return "PARTIAL"
        return "READABLE"

    def review(self, raw):
        if self.status == "UNSUPPORTED":
            raise ValueError("No readable content")
        return evaluate(self.document, raw, complete=self.status == "READABLE")


def _empty(page):
    return DocumentPage(
        page.page_number,
        page.rotation,
        tuple(page.page_obj.mediabox),
        tuple(page.page_obj.cropbox),
        (),
    )


def _bounds(block):
    boxes = [s.rect for s in block.spans]
    return (
        min(b.left for b in boxes),
        min(b.top for b in boxes),
        max(b.right for b in boxes),
        max(b.bottom for b in boxes),
    )


def _merge(native, raster):
    # A partially overlapping OCR line may include native text. Never splice its words.
    boxes = [_bounds(b) for b in native.blocks]
    blocks = list(native.blocks)
    for b in raster.blocks:
        x, y, u, v = _bounds(b)
        if any(
            x < right and left < u and y < bottom and top < v
            for left, top, right, bottom in boxes
        ):
            continue
        blocks.append(
            replace(b, id=f"P{native.number}-B{len(blocks) + 1:03}", paragraph=None)
        )
    return replace(native, blocks=tuple(sorted(blocks, key=lambda b: _bounds(b)[1])))


def _read(page, remaining, deadline):
    start = time.monotonic()
    blank = _empty(page)
    native = blank
    reason = "LAYOUT"
    try:
        has_image = bool(page.images)
        if has_image and not page.chars:
            reason = "SCAN"
        else:
            native = parser._page(page, remaining, layer="native")
            if not has_image:
                return native, PageState(
                    "GOOD" if native.blocks else "BLANK",
                    "NATIVE" if native.blocks else "EMPTY",
                    round((time.monotonic() - start) * 1000),
                )
            reason = "MIXED"
    except parser.UnsupportedDocument as exc:
        if str(exc) in (
            "Invalid viewport",
            "Document text limit",
            "Complex vector layout",
        ):
            return blank, PageState("UNREADABLE", "RESOURCE_OR_VIEWPORT")
    except (
        parser.PdfminerException,
        parser.PSException,
        parser.MalformedPDFException,
        ValueError,
        ArithmeticError,
    ):
        return blank, PageState("UNREADABLE", "PAGE_DECODE")
    mid = time.monotonic()
    native_ms = round((mid - start) * 1000)
    quality = "DEGRADED" if native.blocks else "UNREADABLE"
    if os.environ.get("MT1_OCR") != "tesseract-vie":
        return native, PageState(quality, "OCR_DISABLED", native_ms)
    if deadline - mid <= 10:
        return native, PageState(quality, "OCR_BUDGET", native_ms)
    try:
        raster = parser._page(page, remaining, layer="ocr")
    except (
        ValueError,
        KeyError,
        IndexError,
        ArithmeticError,
        parser.PdfminerException,
        parser.PSException,
        parser.MalformedPDFException,
    ):
        return native, PageState(
            quality, "OCR_FAILED", native_ms, round((time.monotonic() - mid) * 1000)
        )
    elapsed = round((time.monotonic() - mid) * 1000)
    if native.blocks:
        merged = _merge(native, raster)
        if sum(len(b.text) for b in merged.blocks) > remaining:
            return native, PageState("DEGRADED", "TEXT_BUDGET", native_ms, elapsed)
        return merged, PageState("DEGRADED", "MIXED", native_ms, elapsed)
    return raster, PageState(
        "GOOD" if reason == "SCAN" else "DEGRADED", reason, native_ms, elapsed
    )


def recover(content, *, missing=False, seconds=45):
    """missing is supplied only when there is independent evidence of missing pages."""
    deadline = time.monotonic() + min(45, seconds)
    verified = validate_pdf(content)
    remaining = parser.MAX_DOCUMENT_CHARS
    pages = []
    states = []
    cancelled = parser.cancel_parse.get()
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        if len(pdf.pages) != verified.page_count:
            raise parser.UnsupportedDocument("Page count mismatch")
        for page in pdf.pages:
            try:
                if cancelled is not None and cancelled.is_set():
                    raise TimeoutError("Extraction cancelled")
                if time.monotonic() >= deadline:
                    raise TimeoutError("Extraction deadline")
                if remaining <= 0:
                    parsed, state = _empty(page), PageState("UNREADABLE", "TEXT_BUDGET")
                else:
                    parsed, state = _read(page, remaining, deadline)
                used = sum(len(b.text) for b in parsed.blocks)
                if used > remaining:
                    parsed, state = _empty(page), PageState("UNREADABLE", "TEXT_BUDGET")
                else:
                    remaining -= used
                pages.append(parsed)
                states.append(state)
            finally:
                page.close()
    if time.monotonic() >= deadline or (cancelled is not None and cancelled.is_set()):
        raise TimeoutError("Extraction deadline or cancellation")
    return Recovery(ParsedDocument(tuple(pages)), tuple(states), missing)
