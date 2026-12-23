"""Single-column PDFs, ruled tables and opt-in local OCR for raster pages."""

import hashlib
import io
import logging
import math
import unicodedata
from contextvars import ContextVar
from copy import copy
from threading import Event

import pdfplumber
from pdfminer.psexceptions import PSException
from pdfplumber.page import Page
from pdfplumber.utils.exceptions import MalformedPDFException, PdfminerException

from app.modules.documents.storage import MAX_PDF_BYTES
from app.modules.documents.validation import ValidatedPdf, validate_pdf

from .document_schema import (
    BoundingBox,
    DocumentBlock,
    DocumentPage,
    ParsedDocument,
    SourceSpan,
)

# Match documents.validation's policy for diagnostics containing PDF data.
for name in ("pdfminer", "pdfplumber"):
    logger = logging.getLogger(name)
    logger.addHandler(logging.NullHandler())
    logger.propagate = False


# asyncio.to_thread copies this context but cannot kill a running PDF worker.
cancel_parse: ContextVar[Event | None] = ContextVar("cancel_parse", default=None)


MAX_DOCUMENT_CHARS = 40_000


class UnsupportedDocument(ValueError):
    """A validated PDF cannot be mapped reliably to source text."""


def _rect(glyph, crop, rotation):
    left, top, right, bottom = crop
    x = (glyph["x0"] - left) / (right - left)
    y = (glyph["top"] - top) / (bottom - top)
    u = (glyph["x1"] - left) / (right - left)
    v = (glyph["bottom"] - top) / (bottom - top)
    if not (0 <= x < u <= 1 and 0 <= y < v <= 1):
        raise UnsupportedDocument("Invalid or clipped glyph")
    return BoundingBox(
        *{
            0: (x, y, u, v),
            90: (1 - v, x, 1 - y, u),
            180: (1 - u, 1 - v, 1 - x, 1 - y),
            270: (y, 1 - u, v, 1 - x),
        }[rotation]
    )


def _lines(chars):
    lines = []
    for g in sorted(chars, key=lambda c: -c["matrix"][5]):
        a, b, c, d, _, baseline = g["matrix"]
        if a <= 0 or d <= 0 or abs(b) > 0.001 or abs(c) > 0.001:
            raise UnsupportedDocument("Non-horizontal writing")
        if not lines or abs(lines[-1][0]["matrix"][5] - baseline) > 2:
            lines.append([])
        lines[-1].append(g)
    return lines


def _label(text):
    name, separator, value = text.strip().partition(":")
    return bool(
        separator
        and 0 < len(name.split()) <= 8
        and name[0:1].isalpha()
        and all(c.isalpha() or c in " -_/()" for c in name)
    ), bool(value.strip())


def _split_line(line):
    """Keep explicit label/value pairs together, separate other wide gaps."""
    segments = [[]]
    previous = None
    for glyph in sorted(line, key=lambda g: round(g["x0"], 5)):
        if previous and glyph["x0"] - previous["x1"] > 2 * max(
            glyph["size"], previous["size"]
        ):
            segments.append([])
        segments[-1].append(glyph)
        previous = glyph
    if len(segments) == 2:
        left, right = ("".join(g["text"] for g in part).strip() for part in segments)
        if _label(left) == (True, False) and right and not _label(right)[0]:
            return [(line, True)]
    return [(part, False) for part in segments]


def _reading_order(page):
    previous_bottom = None
    for top, line, cell in _layout(page):
        parts = [(line, False)] if cell else _split_line(line)
        split = len(parts) > 1
        # Adjacent unlabelled rows may be parallel columns or an unruled table.
        ambiguous = split and not all(
            _label("".join(g["text"] for g in part)) == (True, True)
            for part, _ in parts
        )
        if (
            ambiguous
            and previous_bottom is not None
            and top - previous_bottom <= 2 * max(g["size"] for g in line)
        ):
            raise UnsupportedDocument("Ambiguous columns or overlapping text")
        previous_bottom = max(g["bottom"] for g in line) if ambiguous else None
        for part, allow_gap in parts:
            yield part, cell, allow_gap, split


def _content(line, crop, rotation, *, label_value_gap=False):
    chunks, spans, origins, normalized = [], [], [], []
    separators = set()
    offset = 0
    previous = None
    for g in sorted(line, key=lambda c: round(c["x0"], 5)):
        text = g["text"]
        if not text or any(unicodedata.category(ch).startswith("C") for ch in text):
            raise UnsupportedDocument("Unreadable glyph")
        if unicodedata.combining(text[0]):
            if not chunks or chunks[-1].isspace() or abs(g["x0"] - previous["x1"]) > 2:
                raise UnsupportedDocument("Unattached accent")
            chunks[-1] += text
            offset += len(text)
            last = spans[-1]
            spans[-1] = SourceSpan(last.start, offset, last.rect)
            continue
        if previous:
            gap = g["x0"] - previous["x1"]
            size = max(g["size"], previous["size"])
            if (gap > 2 * size and not label_value_gap) or gap < -0.2 * size:
                raise UnsupportedDocument("Ambiguous columns or overlapping text")
            if gap > 0.2 * size and not (chunks[-1].isspace() or text.isspace()):
                # A geometric separator has no source glyph or invented rectangle.
                separators.add(len(spans))
        chunks.append(text)
        spans.append(SourceSpan(offset, offset + len(text), _rect(g, crop, rotation)))
        offset += len(text)
        previous = g
    original = "".join(chunks)
    if "(cid:" in original or "\ufffd" in original:
        raise UnsupportedDocument("Unmapped characters")
    for i, s in enumerate(spans):
        if i in separators:
            normalized.append(" ")
            origins.append((i, i))
        for char in unicodedata.normalize("NFC", original[s.start : s.end]):
            if char.isspace():
                if not normalized:
                    continue
                if normalized[-1] == " ":
                    origins[-1] = (origins[-1][0], i + 1)
                    continue
                char = " "
            normalized.append(char)
            origins.append((i, i + 1))
    if normalized and normalized[-1] == " ":
        origins.pop()
        normalized.pop()
    return original, "".join(normalized), tuple(spans), tuple(origins)


def _inside(g, box):
    x = (g["x0"] + g["x1"]) / 2
    y = (g["top"] + g["bottom"]) / 2
    return box[0] <= x < box[2] and box[1] <= y < box[3]


def _layout(page):
    remaining = page.chars
    entries = []
    if len(page.edges) > 1000:
        raise UnsupportedDocument("Complex vector layout")
    for table_id, table in enumerate(page.find_tables(), 1):
        rows = table.rows
        if len(rows) < 2 or len(rows[0].cells) < 2 or len(table.cells) > 200:
            raise UnsupportedDocument("Unsupported grid")
        chars = [g for g in remaining if _inside(g, table.bbox)]
        remaining = [g for g in remaining if not _inside(g, table.bbox)]
        for r, row in enumerate(rows, 1):
            for col, cell in enumerate(row.cells, 1):
                if cell is None:
                    raise UnsupportedDocument("Merged cells")
                selected = [g for g in chars if _inside(g, cell)]
                if any(g["x0"] < cell[0] or g["x1"] > cell[2] for g in selected):
                    raise UnsupportedDocument("Text crosses cell boundary")
                chars = [g for g in chars if not _inside(g, cell)]
                for line in _lines(selected):
                    entries.append((table.bbox[1], line, (table_id, r, col)))
        if chars:
            raise UnsupportedDocument("Unassigned table text")
    entries.extend(
        (min(g["top"] for g in line), line, ()) for line in _lines(remaining)
    )
    return sorted(entries, key=lambda entry: entry[0])


def _page(source, remaining, *, layer="auto"):
    # pdfminer applies /Rotate during layout. Extract in unrotated user space
    # once, then rotate only the cropped coordinates for the viewer.
    obj = copy(source.page_obj)
    obj.attrs = {**obj.attrs, "Rotate": 0}
    obj.rotate = 0
    number = source.page_number
    page = Page(source.pdf, obj, number)
    try:
        media = page.mediabox
        crop = tuple(
            fn(a, b)
            for fn, a, b in zip((max, max, min, min), media, page.cropbox, strict=True)
        )
        if (
            not all(map(math.isfinite, crop))
            or crop[0] >= crop[2]
            or crop[1] >= crop[3]
        ):
            raise UnsupportedDocument("Invalid viewport")
        if sum(len(g["text"]) for g in page.chars) > remaining:
            raise UnsupportedDocument("Document text limit")
        area = (crop[2] - crop[0]) * (crop[3] - crop[1])
        if (
            not page.chars
            and not page.images
            and not page.edges
            and not page.curves
            and not page.annots
            and not page.objects
        ):
            return DocumentPage(
                number, source.rotation, tuple(obj.mediabox), tuple(obj.cropbox), ()
            )
        if layer == "ocr" or (layer == "auto" and page.images and not page.chars):
            from .ocr import scan_page

            blocks = scan_page(page, source.rotation, crop, remaining, _rect)
            return DocumentPage(
                number, source.rotation, tuple(obj.mediabox), tuple(obj.cropbox), blocks
            )
        if layer != "native" and any(
            im["width"] * im["height"] > area / 2 for im in page.images
        ):
            raise UnsupportedDocument("Hybrid page with ambiguous image and text")
        blocks = []
        heading = None
        paragraph = 0
        last_bottom = None
        usable_letters = 0
        for line, cell, allow_gap, split in _reading_order(page):
            if split:
                last_bottom = None
            text, norm, spans, origins = _content(
                line, crop, source.rotation, label_value_gap=allow_gap
            )
            if not norm:
                continue
            letters = sum(ch.isalpha() for ch in text)
            # Isolated single-letter fragments do not establish a usable text layer.
            if not split or letters >= 2:
                usable_letters += letters
            is_heading = norm.endswith(":") or (
                norm.isupper() and len(norm.split()) >= 2
            )
            kind = "cell" if cell else "heading" if is_heading else "line"
            if kind == "line":
                gap_limit = max(g["size"] for g in line)
                if (
                    last_bottom is None
                    or min(g["top"] for g in line) - last_bottom > gap_limit
                ):
                    paragraph += 1
                last_bottom = None if split else max(g["bottom"] for g in line)
            else:
                last_bottom = None
            key = f"P{number}-B{len(blocks) + 1:03}"
            blocks.append(
                DocumentBlock(
                    key,
                    number,
                    kind,
                    text,
                    norm,
                    spans,
                    origins,
                    heading if kind != "heading" else None,
                    paragraph if kind == "line" else None,
                    *cell,
                )
            )
            if kind == "heading" and not split:
                heading = key
        if usable_letters < 2:
            raise UnsupportedDocument("Missing usable text layer")
        return DocumentPage(
            number,
            source.rotation,
            tuple(obj.mediabox),
            tuple(obj.cropbox),
            tuple(blocks),
        )
    finally:
        page.close()


def parse_pdf(
    content: bytes, *, validated: ValidatedPdf | None = None
) -> ParsedDocument:
    """Use only trusted metadata returned by validate_pdf for the same bytes."""
    if validated is None:
        validated = validate_pdf(content)
    elif (
        not 0 < len(content) <= MAX_PDF_BYTES
        or validated.size_bytes != len(content)
        or validated.page_count < 1
        or hashlib.sha256(content).hexdigest() != validated.content_sha256
    ):
        raise UnsupportedDocument("Validated document mismatch")
    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            if len(pdf.pages) != validated.page_count:
                raise UnsupportedDocument("Page count mismatch")
            remaining = MAX_DOCUMENT_CHARS
            pages = []
            cancelled = cancel_parse.get()
            for page in pdf.pages:
                if cancelled is not None and cancelled.is_set():
                    raise TimeoutError("Extraction cancelled")
                parsed = _page(page, remaining)
                remaining -= sum(len(b.text) for b in parsed.blocks)
                if remaining < 0:
                    raise UnsupportedDocument("Document text limit")
                pages.append(parsed)
            if not any(p.blocks for p in pages):
                raise UnsupportedDocument("Blank document")
            return ParsedDocument(tuple(pages))
    except UnsupportedDocument:
        raise
    except (
        PSException,
        MalformedPDFException,
        PdfminerException,
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        ArithmeticError,
        RecursionError,
    ):
        raise UnsupportedDocument("Unreadable layout") from None
