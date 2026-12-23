"""Offline semantic ablations, no production configuration switches."""

import json

from app.core.extraction_config import reject_duplicate_keys
from app.modules.extraction.real_ai.extraction_schema import parse_extraction_json
from app.modules.extraction.real_ai.item_validation import (
    PROMPT,
    PROMPT_5_1,
    Response,
    _check,
    _semantic,
    field_result,
    ground_fields,
    retry_delay,
)
from app.modules.extraction.real_ai.item_validation import evaluate as checked
from app.modules.extraction.real_ai.pipeline import item_key
from app.modules.extraction.real_ai.validation import (
    SemanticValidationError,
    validate_item,
)

__all__ = [
    "PROMPT",
    "PROMPT_5_1",
    "Response",
    "compare_v4",
    "evaluate",
    "repair_item",
    "retry_delay",
]


def compare_v4(doc, raw):
    """Per-item ablation only. Keep v4 attributes absent, never infer status."""
    events = []
    for name, group in parse_extraction_json(raw).groups:
        seen = {}
        for index, item in enumerate(group.items):
            refs = _check(doc, item)
            warnings = []
            if isinstance(refs, str):
                a = b = c = refs
            else:
                b = None
                try:
                    validate_item(name, item, refs, doc)
                    a = (
                        "DUPLICATE_ASSERTION_CONFLICT"
                        if seen.get(item_key(item), item.assertion) != item.assertion
                        else None
                    )
                except SemanticValidationError as exc:
                    a = exc.rule_id
                if not a:
                    seen[item_key(item)] = item.assertion
                c = _semantic(doc, item, refs, warnings)
            events.append(
                {
                    "group": name,
                    "index": index,
                    "A": a,
                    "B": b,
                    "C": c,
                    "warnings": warnings,
                }
            )
    return events


def evaluate(doc, raw, *, complete, mode="C", truncated=False):
    """Compare B (schema + grounding) and C on identical v5 JSON, offline only."""
    if mode not in ("B", "C") or truncated:
        raise ValueError("truncated" if truncated else "invalid_mode")
    if mode == "C":
        return checked(doc, raw, complete=complete)
    return {
        name: field_result(
            [(item, refs, []) for _, item, refs in grounded], issues, complete
        )
        for name, issues, grounded in ground_fields(doc, raw)
    }


def repair_item(doc, raw, name, index, replacement, *, complete):
    """Replay a single targeted correction. Keep rejected items on empty/invalid repair."""
    before = evaluate(doc, raw, complete=complete)
    if (
        type(index) is not int
        or (index, "ITEM_SCHEMA_INVALID") not in before[name]["issues"]
        and (index, "QUOTE_UNRESOLVED") not in before[name]["issues"]
    ):
        raise ValueError("invalid_repair_target")
    if not isinstance(replacement, dict):
        return before
    data = json.loads(raw, object_pairs_hook=reject_duplicate_keys)
    data["groups"][name]["items"][index] = replacement
    after = evaluate(doc, json.dumps(data), complete=complete)
    return before if any(i == index for i, _ in after[name]["issues"]) else after
