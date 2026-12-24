"""Verify evidence without combining unrelated regions."""

import re
import unicodedata
from dataclasses import dataclass
from math import isfinite

from .document_schema import DocumentBlock, ParsedDocument, SourceSpan
from .extraction_schema import Evidence


class GroundingError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Citation:
    block_id: str
    page: int
    source_text: str
    start: int
    end: int
    spans: tuple[SourceSpan, ...]
    source_type: str = "native"


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def _locations(text: str, quote: str) -> list[int]:
    return [m.start() for m in re.finditer(f"(?={re.escape(quote)})", text)]


def _ocr_punctuation_only(
    block: DocumentBlock, quote: str, prefix: str, suffix: str
) -> bool:
    # OCR boxes cover whole words. Keep number boundaries and medical symbols strict.
    punctuation = ",.;:!?…"
    return (
        block.source_type == "ocr"
        and bool(prefix or suffix)
        and all(char in punctuation for char in prefix + suffix)
        and (not prefix or quote[0].isalpha())
        and (not suffix or quote[-1].isalpha())
    )


def _match(block: DocumentBlock, quote: str) -> tuple[int, int, tuple[SourceSpan, ...]]:
    exact = _locations(block.text, quote)
    query = normalize(quote)
    matches = _locations(block.normalized, query) if query else []
    if len(exact) > 1 or len(matches) > 1:
        raise GroundingError("Ambiguous source quote")
    if exact:
        start = exact[0]
        end = start + len(quote)
        spans = tuple(s for s in block.spans if s.start < end and start < s.end)
        if not spans:
            raise GroundingError("Quote cuts a source span")
        source_start, source_end = spans[0].start, spans[-1].end
        if source_start != start or source_end != end:
            if not _ocr_punctuation_only(
                block,
                quote,
                block.text[source_start:start],
                block.text[end:source_end],
            ):
                raise GroundingError("Quote cuts a source span")
            start, end = source_start, source_end
    elif len(matches) == 1:
        left, right = matches[0], matches[0] + len(query)
        spans = block.source_spans(left, right)
        if not spans:
            raise GroundingError("Quote has no source spans")
        start, end = spans[0].start, spans[-1].end
        first, last = block.origins[left][0], block.origins[right - 1][1]

        def cut_characters(start: int, end: int) -> str:
            return "".join(
                block.normalized[i]
                for i in range(start, end)
                if (a := block.origins[i][0]) < (b := block.origins[i][1])
                and a < last
                and first < b
            )

        prefix = cut_characters(0, left)
        suffix = cut_characters(right, len(block.origins))
        if (prefix or suffix) and not _ocr_punctuation_only(
            block, query, prefix, suffix
        ):
            raise GroundingError("Quote cuts a source span")
    else:
        raise GroundingError("Quote absent from block")
    return start, end, spans


def ground_evidence(document: ParsedDocument, evidence: Evidence) -> Citation:
    block = document.index.get(evidence.block_id)
    if block is None or not 1 <= block.page <= len(document.pages):
        raise GroundingError("Unknown source block")
    page = document.pages[block.page - 1]
    if page.number != block.page:
        raise GroundingError("Invalid source page")
    start, end, spans = _match(block, evidence.quote)
    for span in spans:
        r = span.rect
        if not (
            all(map(isfinite, (r.left, r.top, r.right, r.bottom)))
            and 0 <= r.left < r.right <= 1
            and 0 <= r.top < r.bottom <= 1
        ):
            raise GroundingError("Invalid source coordinates")
    return Citation(
        block.id,
        page.number,
        block.text[start:end],
        start,
        end,
        spans,
        block.source_type,
    )
