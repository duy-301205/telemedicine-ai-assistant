"""Research only. Never change the production validator or the evidence it receives."""

from app.modules.extraction.real_ai.validation import (
    _ACTIVE,
    _FAMILY,
    _NEGATION,
    _OTHER_DATE,
    _PATIENT,
    _TEST,
    _TIME_VALUE,
    SemanticValidationError,
    _clauses,
    _contains,
    _text,
)
from validation_v2 import validate_item


def _single_statement(doc, refs):
    if len(refs) != 1:
        return ""
    ref = refs[0]
    source = _text(ref.source_text)
    if source != _text(doc.index[ref.block_id].text):
        return ""
    parts = [c.strip() for c in _clauses(source) if c.strip()]
    return parts[0] if len(parts) == 1 else ""


def _emphasis(statement, value):
    left, join, right = statement.removeprefix("không những ").partition(" mà còn ")
    return (
        statement.startswith("không những ")
        and bool(join and left and right)
        and not _NEGATION.search(left + " " + right)
        and value in (left, right)
    )


def _family_subject(statement, subject, value):
    # A patient noun can modify the family role, but cannot replace it.
    role = _FAMILY.match(subject)
    if not role or not _PATIENT.fullmatch(subject[role.end() :].strip()):
        return False
    if not statement.startswith(subject + " "):
        return False
    rest = statement[len(subject) :]
    return (
        _contains(value, rest)
        and not _PATIENT.search(rest)
        and not _FAMILY.search(rest)
        and not _NEGATION.search(rest)
    )


def _linked_cells(doc, refs, value):
    if len(refs) != 2:
        return False
    label, date = refs
    a, b = (doc.index[r.block_id] for r in refs)
    return (
        a.table is not None
        and (a.page, a.table, a.row) == (b.page, b.table, b.row)
        and a.column + 1 == b.column
        and _text(date.source_text) == value == _text(b.text)
        and _TIME_VALUE.search(value)
        and _text(label.source_text) == _text(a.text)
        and _TEST.search(_text(a.text))
        and not _OTHER_DATE.search(_text(a.text))
        and not _NEGATION.search(_text(a.text))
        and not _TIME_VALUE.search(a.text)
    )


def _current_medication(doc, refs, item):
    # A status must refer to the same item, not a remote line about another drug.
    value = _text(item.value)
    for ref in refs:
        source = _text(ref.source_text)
        if any(_ACTIVE.search(c) and _contains(value, c) for c in _clauses(source)):
            return True
    blocks = [doc.index[r.block_id] for r in refs]
    if blocks and blocks[0].table is not None:
        return all(b.table is not None for b in blocks)  # A already checks the row
    if len(blocks) != 2 or blocks[0].page != blocks[1].page:
        return False
    header, drug = blocks
    page = doc.pages[header.page - 1].blocks
    title = _text(header.text).rstrip(":")
    return (
        _text(header.text) == _text(refs[0].source_text)
        and _ACTIVE.fullmatch(title.removeprefix("thuốc "))
        and _contains(value, _text(refs[1].source_text))
        and page.index(drug) == page.index(header) + 1
    )


def candidate_rule(doc, name, item, refs):
    value = _text(item.value)
    statement = _single_statement(doc, refs)
    try:
        validate_item(name, item, refs, doc)
    except SemanticValidationError as exc:
        if exc.rule_id == "POLARITY_MISMATCH" and _emphasis(statement, value):
            return None if item.assertion == "present" else "POLARITY_MISMATCH"
        if exc.rule_id == "FAMILY_SUBJECT_REQUIRED":
            if item.assertion == "present" and _family_subject(
                statement, _text(item.context.subject or ""), value
            ):
                return None
            return "REVIEW_FAMILY_SUBJECT"
        if exc.rule_id == "TEST_TIME_NOT_SUPPORTED":
            if (
                item.assertion == "present"
                and _linked_cells(doc, refs, value)
                and (not item.context.time or _text(item.context.time) == value)
            ):
                return None
            return "REVIEW_TEST_TIME"
        if exc.rule_id == "MEDICATION_NOT_CURRENT":
            return "REVIEW_MEDICATION_STATUS"
        raise
    if name in ("symptoms", "allergies") and any(
        "không những " in _text(doc.index[r.block_id].text) for r in refs
    ):
        # The baseline may accept a negated item for a positive emphasis.
        if not _emphasis(statement, value) or item.assertion != "present":
            return "REVIEW_POLARITY"
    if name == "medications":
        if item.assertion != "present" or not _current_medication(doc, refs, item):
            return "REVIEW_MEDICATION_STATUS"
        if item.context.dose and not all(
            doc.index[r.block_id].table is not None for r in refs
        ):
            dose = _text(item.context.dose)
            if not (
                value.endswith(" " + dose)
                or any(
                    _contains(value + " " + dose, _text(r.source_text)) for r in refs
                )
            ):
                return "REVIEW_DOSE_LINK"
    return None
