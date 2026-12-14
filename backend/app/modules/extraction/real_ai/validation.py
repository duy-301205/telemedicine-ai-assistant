"""Conservative Vietnamese checks over evidence supplied by the document."""

import re

from .document_schema import ParsedDocument
from .extraction_schema import Item
from .grounding import Citation, normalize


class SemanticValidationError(ValueError):
    def __init__(self, rule_id: str, reason: str):
        self.rule_id = rule_id
        super().__init__(reason)


_NEGATION = re.compile(r"\b(?:không|chưa|phủ nhận)\b")
_INACTIVE = re.compile(
    r"\b(?:đã ngừng|đã dừng|ngưng|ngừng|đề xuất|dự kiến|cân nhắc|chưa dùng|không dùng|sẽ dùng)\b"
)
_ACTIVE = re.compile(r"\b(?:đang dùng|đang sử dụng|hiện dùng|hiện sử dụng)\b")
_FAMILY = re.compile(r"\b(?:gia đình|cha|mẹ|anh trai|chị gái|bố|con trai|con gái)\b")
_PATIENT = re.compile(r"\b(?:bệnh nhân|người bệnh)\b")
_TEST = re.compile(r"\b(?:xét nghiệm|lấy mẫu|lấy máu|định lượng)\b")
_TIME_VALUE = re.compile(r"\d")
_OTHER_DATE = re.compile(r"\b(?:nhập viện|kê đơn|xuất viện)\b")


def _text(value: str) -> str:
    return normalize(value).casefold()


def _contains(needle: str, text: str) -> bool:
    return bool(re.search(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", text))


def _clauses(text: str) -> list[str]:
    return re.split(r"[;\n]|(?<!\d),(?!\d)|[.!?](?!\d)|\bnhưng\b", text)


def _context_sources(
    citations: tuple[Citation, ...],
    document: ParsedDocument,
    *,
    full_blocks: bool = False,
) -> list[str]:
    """Join only cited spans that actually meet at a paragraph's wrapped line break."""
    sources: list[str] = []
    previous = None
    for citation in citations:
        block = document.index[citation.block_id]
        text = _text(block.text if full_blocks else citation.source_text)
        if previous is not None:
            prior, prior_block = previous
            page = document.pages[citation.page - 1]
            if (
                prior.page == citation.page
                and prior_block.paragraph is not None
                and prior_block.paragraph == block.paragraph
                and prior_block.kind == block.kind == "line"
                and not prior_block.text[prior.end :].strip()
                and not block.text[: citation.start].strip()
                and not prior.source_text.rstrip().endswith((".", "!", "?", ";"))
                and any(
                    left.id == prior_block.id and right.id == block.id
                    for left, right in zip(page.blocks, page.blocks[1:])
                )
            ):
                sources[-1] += " " + text
            else:
                sources.append(text)
        else:
            sources.append(text)
        previous = citation, block
    return sources


def validate_item(
    group: str,
    item: Item,
    citations: tuple[Citation, ...],
    document: ParsedDocument,
) -> None:
    sources = [_text(c.source_text) for c in citations]
    context_sources = _context_sources(citations, document)
    value = _text(item.value)
    # A model may add or omit the leading negation in its value. Verify it from the source clause.
    target = (
        _NEGATION.sub("", value, count=1).strip() if _NEGATION.match(value) else value
    )
    quoted_clauses = [
        clause
        for src in context_sources
        for clause in _clauses(src)
        if target and _contains(target, clause)
    ]
    if not quoted_clauses:
        raise SemanticValidationError(
            "VALUE_NOT_SUPPORTED", "Value not supported by evidence"
        )
    context_lines = _context_sources(citations, document, full_blocks=True)
    headings = [
        _text(document.index[block.heading_id].text)
        for citation in citations
        if (block := document.index[citation.block_id]).heading_id in document.index
    ]
    matching = [
        clause
        for line in context_lines
        for clause in _clauses(line)
        if _contains(target, clause)
    ]
    for context in (item.context.subject, item.context.time, item.context.dose):
        if context is not None and not any(
            _contains(_text(context), s) for s in context_sources
        ):
            raise SemanticValidationError(
                "CONTEXT_NOT_SUPPORTED", "Context not supported by evidence"
            )

    if group in {"symptoms", "allergies"}:
        # Check the preceding clause so a later negated finding does not negate this item.
        polarity = {bool(_NEGATION.search(c.split(target, 1)[0])) for c in matching}
        quoted_polarity = {
            bool(_NEGATION.search(c.split(target, 1)[0])) for c in quoted_clauses
        }
        if item.assertion == "conflicting":
            if len(polarity) != 2 or len(quoted_polarity) != 2:
                raise SemanticValidationError(
                    "CONFLICT_EVIDENCE_REQUIRED", "Conflict requires opposing evidence"
                )
        elif item.assertion in {"present", "negated"} and (
            polarity != {item.assertion == "negated"}
            or quoted_polarity != {item.assertion == "negated"}
        ):
            raise SemanticValidationError(
                "POLARITY_MISMATCH", "Evidence polarity contradicts assertion"
            )
        elif len(polarity) == 2:
            raise SemanticValidationError(
                "CONFLICT_ASSERTION_REQUIRED",
                "Opposing evidence requires conflicting status",
            )
    if group == "medications":
        cited_rows = set()
        for citation in citations:
            block = document.index[citation.block_id]
            if block.table is not None:
                cited_rows.add((block.page, block.table, block.row))
                row = document.pages[block.page - 1].blocks
                context_lines.extend(
                    _text(cell.text)
                    for cell in row
                    if cell.table == block.table and cell.row == block.row
                )
        if len(cited_rows) > 1:
            raise SemanticValidationError(
                "MEDICATION_ROW_MISMATCH", "Medication context spans unrelated rows"
            )
        if any(_INACTIVE.search(s) for s in context_lines) or not any(
            _ACTIVE.search(s) for s in sources
        ):
            raise SemanticValidationError(
                "MEDICATION_NOT_CURRENT", "Medication not documented as current"
            )
    if group == "medical_history" and any(
        _FAMILY.search(s) for s in context_lines + headings
    ):
        subject = _text(item.context.subject or "")
        if subject == "" or _PATIENT.search(subject) or not _FAMILY.search(subject):
            raise SemanticValidationError(
                "FAMILY_SUBJECT_REQUIRED", "Family history lacks family subject"
            )
    if group == "test_times":
        time = _text(item.context.time or item.value)
        clauses = [
            clause for s in sources for clause in _clauses(s) if _contains(time, clause)
        ]
        # Require the test label in the same clause as the time to avoid date attribution errors.
        if not _TIME_VALUE.search(time) or not any(
            _TEST.search(c) and not _OTHER_DATE.search(c) for c in clauses
        ):
            raise SemanticValidationError(
                "TEST_TIME_NOT_SUPPORTED", "Time not attributable to a test"
            )
