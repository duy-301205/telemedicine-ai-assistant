"""Offsets are half-open Python string indices. Page and cell numbers start at 1."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal


@dataclass(frozen=True, slots=True)
class BoundingBox:
    """Normalized top-left coordinates in the rotated, cropped PDF.js viewport."""

    left: float
    top: float
    right: float
    bottom: float


@dataclass(frozen=True, slots=True)
class SourceSpan:
    start: int
    end: int
    rect: BoundingBox


@dataclass(frozen=True, slots=True)
class DocumentBlock:
    id: str
    page: int
    kind: Literal["line", "heading", "cell"]
    text: str
    normalized: str
    spans: tuple[SourceSpan, ...]
    # Each normalized character maps to a range of source span indices.
    origins: tuple[tuple[int, int], ...]
    heading_id: str | None
    paragraph: int | None
    table: int | None = None
    row: int | None = None
    column: int | None = None
    source_type: Literal["native", "ocr"] = "native"

    def source_spans(self, start: int, end: int) -> tuple[SourceSpan, ...]:
        """Return individual pieces of evidence without unioning disjoint boxes."""
        if not 0 <= start < end <= len(self.normalized):
            raise ValueError("Invalid normalized range")
        return self.spans[self.origins[start][0] : self.origins[end - 1][1]]


@dataclass(frozen=True, slots=True)
class DocumentPage:
    number: int
    rotation: int
    # PDF user space, before rotation.
    media_box: tuple[float, float, float, float]
    crop_box: tuple[float, float, float, float]
    blocks: tuple[DocumentBlock, ...]


@dataclass(frozen=True, slots=True)
class ParsedDocument:
    pages: tuple[DocumentPage, ...]
    index: Mapping[str, DocumentBlock] = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        index = {}
        for page in self.pages:
            for block in page.blocks:
                if block.id in index or block.page != page.number:
                    raise ValueError("Invalid block identity")
                index[block.id] = block
        object.__setattr__(self, "index", MappingProxyType(index))
