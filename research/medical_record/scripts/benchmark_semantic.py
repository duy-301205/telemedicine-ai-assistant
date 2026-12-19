"""Offline only. Compare semantic decisions, never call a provider or persist clinical facts."""

import argparse
import hashlib
import json
from collections import Counter
from math import ceil
from pathlib import Path
from time import perf_counter

from app.core.extraction_config import require_synthetic_approval
from app.modules.extraction.real_ai import UnsupportedDocument, parse_pdf
from app.modules.extraction.real_ai.extraction_schema import (
    Groups,
    parse_extraction_json,
)
from app.modules.extraction.real_ai.grounding import (
    GroundingError,
    ground_evidence,
    normalize,
)
from app.modules.extraction.real_ai.pipeline import item_key
from app.modules.extraction.real_ai.validation import (
    SemanticValidationError,
    _contains,
    _context_sources,
)
from prepare_dev import ROOT
from run_extraction import (
    SCHEMA_VERSION,
    _experiment_path,
    _write_json,
    read_record,
)
from run_extraction import (
    read_replay as _read_replay,
)
from semantic_candidate import candidate_rule
from starlette.exceptions import HTTPException
from validation_v2 import validate_item

MODEL = "gemini-3.5-flash-lite"
MODES = ("A", "B", "C", "C+")
DEV = ROOT / "datasets/development/mt1-24"
LIVE = ROOT / "experiments/mt1-24-live"
BASELINE_KEY = "fe28738cba4f8fa70bdbe14f9d8216430d939a7209566df609f1e33b0ec6b6d5"
PROMPT_VERSION = "extraction_v3"
PIPELINE_VERSION = "mt1-v2"
PARSER_VERSION = "pdf-layout-v2"


def read_replay(path, digest, model):
    return _read_replay(
        path, digest, model, prompt=PROMPT_VERSION, parser=PARSER_VERSION
    )


def decision(mode, doc, name, item, refs, seen):
    if mode == "A":
        validate_item(name, item, refs, doc)
    elif mode == "C+":
        rule = candidate_rule(doc, name, item, refs)
        if rule:
            return rule
    elif mode == "C":
        # Literal support only. Do not infer clinical status from vocabulary.
        quotes = _context_sources(refs, doc)
        for key, field in {"value": item.value, **item.context.model_dump()}.items():
            if field and not any(
                _contains(normalize(field).casefold(), q) for q in quotes
            ):
                return (
                    "VALUE_NOT_SUPPORTED" if key == "value" else "CONTEXT_NOT_SUPPORTED"
                )
    elif mode != "B":
        raise ValueError("Unknown experiment")
    key = item_key(item)
    if mode != "B" and key in seen and seen[key] != item.assertion:
        return "DUPLICATE_ASSERTION_CONFLICT"
    return None


def identity(name, row):
    return (
        name,
        row["assertion"],
        *(
            normalize(x or "")
            for x in (
                row["value"],
                row["context"]["subject"],
                row["context"]["time"],
                row["context"]["dose"],
            )
        ),
    )


def normalized_identity(name, row):
    group, assertion, value, subject, time, dose = identity(name, row)
    if group == "medications" and dose:
        value = value.removesuffix(" " + dose)
    if group == "test_times" and time == value:
        time = ""
    return group, assertion, value, subject, time, dose


def evaluate(doc, raw, gold, mode):
    """One frozen response. Inspect even candidates after the first error for attribution."""
    groups = parse_extraction_json(raw).groups
    expected_by_key = {identity(r["group"], r): r for r in gold or []}
    candidates = {normalized_identity(r["group"], r): r for r in gold or []}
    if len(candidates) != len(gold or []):
        raise ValueError("Ambiguous normalized draft")
    matched = set()
    events = []
    for name, group in groups:
        seen = {}
        emitted = set()
        for index, item in enumerate(group.items):
            refs = ()
            try:
                refs = tuple(ground_evidence(doc, e) for e in item.evidence)
                rule = decision(mode, doc, name, item, refs, seen)
            except GroundingError:
                rule = "SOURCE_NOT_VERIFIED"
            except SemanticValidationError as exc:
                rule = exc.rule_id
            key = item_key(item)
            duplicate = not rule and (key, item.assertion) in emitted
            if not rule:
                seen[key] = item.assertion
                emitted.add((key, item.assertion))
            expected = expected_by_key.get(identity(name, item.model_dump()))
            common_key = normalized_identity(name, item.model_dump())
            reference = candidates.get(common_key)
            equivalent = bool(reference) and common_key not in matched
            if equivalent and not rule and not duplicate:
                matched.add(common_key)
            complete = bool(reference) and sorted(
                (c.page, normalize(c.source_text)) for c in refs
            ) == sorted(
                (e["page"], normalize(e["quote"])) for e in reference["evidence"]
            )
            events.append(
                {
                    "group": name,
                    "index": index,
                    "accepted": not rule,
                    "rule_id": rule,
                    "duplicate": duplicate,
                    "grounded": bool(refs),
                    "correct": bool(expected) if gold is not None else None,
                    "citation_exact": bool(expected) and complete
                    if gold is not None
                    else None,
                    "normalized_correct": equivalent if gold is not None else None,
                    "complete_evidence": complete if gold is not None else None,
                }
            )
    return events


def ratio(n, d):
    return n / d if d else None


def summarize(rows):
    counts = Counter(r["status"] for r in rows)
    items = [e for r in rows for e in r["items"]]
    scored = [e for e in items if e["correct"] is not None]
    semantic = [e for e in scored if e["grounded"]]
    published = [
        e
        for r in rows
        if r["status"] == "success"
        for e in r["items"]
        if not e["duplicate"] and e["correct"] is not None
    ]

    def metrics(group=None, field="correct"):
        predictions = [e for e in published if group is None or e["group"] == group]
        tp = sum(e[field] for e in predictions)
        fp = len(predictions) - tp
        fn = (
            sum(
                sum(n for g, n in r["gold"].items() if group is None or group == g)
                for r in rows
            )
            - tp
        )
        return {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": ratio(tp, tp + fp),
            "recall": ratio(tp, tp + fn),
            "f1": ratio(2 * tp, 2 * tp + fp + fn),
        }

    times = sorted(r["offline_ms"] for r in rows)
    false_accept = sum(e["accepted"] and not e["correct"] for e in semantic)
    false_reject = sum(not e["accepted"] and e["correct"] for e in semantic)
    labeled = all(r["gold"] is not None for r in rows) and not counts["missing_replay"]
    summary = {
        "cases": len(rows),
        "status": counts,
        "success_rate": ratio(counts["success"], len(rows)),
        "unsupported_rate": ratio(counts["unsupported"], len(rows)),
        "accepted": sum(e["accepted"] for e in items),
        "rejected": sum(not e["accepted"] for e in items),
        "rules": Counter(e["rule_id"] for e in items if e["rule_id"]),
        "offline_ms": {str(p): times[ceil(len(times) * p / 100) - 1] for p in (50, 95)},
    }
    if labeled:
        per_group = {g: metrics(g) for g in Groups.model_fields}
        normalized = {g: metrics(g, "normalized_correct") for g in Groups.model_fields}
        scores = [m["f1"] for m in normalized.values() if m["f1"] is not None]
        f1s = [m["f1"] for m in per_group.values() if m["f1"] is not None]
        summary.update(
            micro=metrics(),
            normalized={
                "micro": metrics(field="normalized_correct"),
                "groups": normalized,
                "macro_f1": ratio(sum(scores), len(scores)),
            },
            evidence_complete_rate=ratio(
                sum(e["complete_evidence"] for e in published), len(published)
            ),
            evidence_complete_count=sum(e["complete_evidence"] for e in published),
            groups=per_group,
            macro_f1=ratio(sum(f1s), len(f1s)),
            false_accept=false_accept,
            false_reject=false_reject,
            false_accept_rate=ratio(
                false_accept, sum(not e["correct"] for e in semantic)
            ),
            false_reject_rate=ratio(false_reject, sum(e["correct"] for e in semantic)),
            citation_exact_rate=ratio(
                sum(e["citation_exact"] for e in published), len(published)
            ),
            citation_coverage=ratio(
                sum(e["grounded"] for e in published), len(published)
            ),
        )
    return summary


def run_case(code, data, gold, raw, prior_status=None):
    if gold is not None and len({identity(r["group"], r) for r in gold}) != len(gold):
        raise ValueError("Duplicate draft identity")
    start = perf_counter()
    status = prior_status
    try:
        doc = parse_pdf(data)
        if any(not page.blocks for page in doc.pages):
            status = "unsupported"
    except UnsupportedDocument:
        status = "unsupported"
    except HTTPException:
        status = "invalid_pdf"
    shared_ms = (perf_counter() - start) * 1000
    rows = {}
    for mode in MODES:
        start = perf_counter()
        result = status
        events = []
        if not status:
            try:
                events = evaluate(doc, raw, gold, mode)
                result = "success" if all(e["accepted"] for e in events) else "rejected"
            except (ValueError, RecursionError):
                result = "invalid_response"
        rows[mode] = {
            "id": code,
            "status": result,
            "items": events,
            "sha256": hashlib.sha256(data).hexdigest(),
            "raw_sha256": hashlib.sha256(raw.encode()).hexdigest() if raw else None,
            "label_sha256": hashlib.sha256(
                json.dumps(gold, sort_keys=True).encode()
            ).hexdigest()
            if gold is not None
            else None,
            "gold": None if gold is None else Counter(r["group"] for r in gold),
            "parse_ms": shared_ms,
            "offline_ms": shared_ms + (perf_counter() - start) * 1000,
        }
    return rows


def mock_response(code):
    """Deliberate candidate errors for offline plumbing tests, never model predictions."""
    from prepare_dev import CASES, A, H, M, S, T

    number = int(code[3:])
    # group, value, assertion, source block numbers, context overrides
    candidates = {
        1: [(S, "Ho khan", "present", [1], {"time": "3 ngày"})],
        2: [(H, "hen", "present", [1], {})],
        3: [(A, "Penicillin", "present", [1], {})],
        5: [(S, "sốt", "negated", [1], {})],
        6: [(S, "ho", "present", [1], {}), (S, "khó thở", "present", [1], {})],
        7: [(A, "thuốc A", "uncertain", [1], {})],
        8: [(H, "tăng huyết áp", "present", [1], {"subject": "Mẹ bệnh nhân"})],
        9: [(H, "hen", "present", [1], {"subject": "Bố"})],
        10: [
            (H, "hen", "present", [1], {"subject": "Mẹ"}),
            (H, "viêm xoang", "present", [2], {"subject": "Bệnh nhân"}),
        ],
        11: [(M, "Metformin", "present", [1], {})],
        12: [(M, "Metformin", "present", [1, 2], {})],
        13: [
            (M, "A", "present", [1], {"dose": "10 mg"}),
            (M, "B", "present", [1], {"dose": "10 mg"}),
        ],
        14: [(M, "C", "present", [1], {"dose": "2,5 mg"})],
        15: [(T, "12/12/2026", "present", [1, 2], {})],
        16: [(T, "01/12", "present", [1], {})],
        17: [(T, "02/12", "present", [1], {})],
        18: [(H, "tăng huyết áp", "present", [1], {}), (H, "ĐTĐ", "present", [1], {})],
        19: [(S, "sốt", "conflicting", [1, 2], {})],
    }
    groups = {g: {"status": "not_mentioned", "items": []} for g in Groups.model_fields}
    for g, value, assertion, blocks, ctx in candidates.get(number, []):
        groups[g]["status"] = "documented"
        groups[g]["items"].append(
            {
                "value": value,
                "assertion": assertion,
                "context": {"subject": None, "time": None, "dose": None} | ctx,
                "evidence": [
                    {"block_id": f"P1-B{i:03}", "quote": CASES[number - 1][1][i - 1]}
                    for i in blocks
                ],
            }
        )
    return json.dumps({"groups": groups}, ensure_ascii=False)


def approved_raw(data, path):
    require_synthetic_approval(data, ROOT / "manifest.local.json")
    return read_replay(path, hashlib.sha256(data).hexdigest(), MODEL)["raw_text"]


def recorded_case(data, path):
    """Select the first full schema-valid response. A group repair is never a control."""
    manifest = (
        LIVE / "manifest.local.json"
        if path.parent == LIVE
        else ROOT / "manifest.local.json"
    )
    require_synthetic_approval(data, manifest)
    record = read_record(
        path,
        hashlib.sha256(data).hexdigest(),
        MODEL,
        prompt=PROMPT_VERSION,
        parser=PARSER_VERSION,
    )
    if (
        record.get("pipeline_version") != PIPELINE_VERSION
        or record.get("pipeline_key") != BASELINE_KEY
        or record["request_count"] not in (1, 2)
    ):
        raise ValueError("Live configuration mismatch")
    responses = [e for e in record["events"] if e["stage"] == "response"]
    if len(responses) > record["request_count"]:
        raise ValueError("Inconsistent attempt count")
    chosen = next((e for e in responses if e["schema"] == "accepted"), None)
    meta = {
        key: record.get(key)
        for key in ("elapsed_ms", "request_count", "status", "code", "http_status")
    }
    meta["tokens"] = [e.get("tokens") for e in responses]
    meta["model_version"] = chosen.get("model_version") if chosen else None
    if chosen is None:
        return None, "invalid_response" if responses else "provider_error", meta
    return chosen["raw_text"], None, meta


def development(folder):
    manifest = json.loads((DEV / "manifest.json").read_text(encoding="utf8"))
    cases = manifest["cases"]
    if [r["id"] for r in cases] != [f"DEV{i:03}" for i in range(1, 25)] or len(
        {r["sha256"] for r in cases}
    ) != 24:
        raise ValueError("Invalid split")
    for entry in cases:
        code = entry["id"]
        data = (DEV / f"{code}.pdf").read_bytes()
        label = json.loads((DEV / f"{code}.json").read_text(encoding="utf8"))
        if not (
            label["id"] == code
            and hashlib.sha256(data).hexdigest() == entry["sha256"] == label["sha256"]
        ):
            raise ValueError("Mismatched draft")
        raw = None
        status = None
        live = None
        if folder is None:
            raw = mock_response(code)
        else:
            path = folder / f"{code}.diagnostics.json"
            if not path.exists():
                status = "missing_replay"
            else:
                raw, status, live = recorded_case(data, path)
        rows = run_case(code, data, label["facts"], raw, status)
        if live:
            rows["live"] = live
        yield rows


def live_summary(records):
    samples = {r["A"]["id"]: r["live"] for r in records if "live" in r}
    times = sorted(s["elapsed_ms"] for s in samples.values())
    tokens = [t for s in samples.values() for t in s["tokens"] if t]
    return {
        "cases": samples,
        "requests": sum(s["request_count"] for s in samples.values()),
        "responses_with_usage": len(tokens),
        "known_tokens": sum((Counter(t) for t in tokens), Counter()),
        "latency_ms": {
            str(p): times[ceil(len(times) * p / 100) - 1] if times else None
            for p in (50, 95)
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--mock", action="store_true")
    source.add_argument("--replays", type=Path)
    source.add_argument("--hs001", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = _experiment_path(args.out)
    if args.hs001:
        data = (ROOT / "pdfs/HS001_Benh_an_gia_lap_MT1.pdf").read_bytes()
        raw = approved_raw(
            data, ROOT / "experiments/HS001/semantic-live-2.diagnostics.json"
        )
        records = [run_case("HS001", data, None, raw)]
    else:
        records = list(
            development(_experiment_path(args.replays) if args.replays else None)
        )
    report = {
        "experiment": "semantic-abc-plus-v1",
        "input": "mock" if args.mock else "recorded",
        "review": "unscored" if args.hs001 else "draft",
        "model": None if args.mock else MODEL,
        "prompt": PROMPT_VERSION,
        "parser": PARSER_VERSION,
        "pipeline": PIPELINE_VERSION,
        "schema": SCHEMA_VERSION,
        "requests": 0,
        "modes": {},
    }
    if args.replays:
        report["live"] = live_summary(records)
        report["pipeline_key"] = BASELINE_KEY
    for mode in MODES:
        rows = [r[mode] for r in records]
        readable = [
            r for r in rows if r["status"] not in ("unsupported", "invalid_pdf")
        ]
        comparable = [r for r in readable if r["status"] in ("success", "rejected")]
        report["modes"][mode] = {
            "summary": summarize(rows),
            "cases": rows,
            "readable": summarize(readable) if readable else None,
            "comparable": summarize(comparable) if comparable else None,
        }
    _write_json(out, report)
    print(f"offline {report['input']} cases={len(records)} requests=0")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        raise SystemExit("Invalid offline input, approval or output path") from None
