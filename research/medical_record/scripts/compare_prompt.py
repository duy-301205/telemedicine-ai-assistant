"""FR13 offline replay. Run with backend on PYTHONPATH. Never call the provider."""

import json
from uuid import UUID

import benchmark_semantic as b
from app.modules.extraction.provider import _format_display_value, _merge_evidence
from app.modules.extraction.real_ai.gemini_provider import _PROMPT
from app.modules.extraction.real_ai.pipeline import _citation_json
from app.modules.extraction.router import Citation, ExtractedItem
from app.modules.reports.schemas import Citation as ReportCitation
from app.modules.reports.schemas import MedicalFact
from prompt_trial import (
    DEV,
    LIVE,
    PROMPT,
    approved_inputs,
    digest,
    read_input,
    read_trial,
)
from pydantic import Field
from semantic_candidate import _linked_cells, _text


class TrialItem(ExtractedItem):
    additional_citations: list[Citation] = Field(default_factory=list)


class TrialFact(MedicalFact):
    additional_citations: list[ReportCitation] = Field(default_factory=list)


def project(doc, raw, document_id, mode):
    """Re-ground the whole response. No caller-supplied rectangles or partial publication."""
    output = []
    for name, group in b.parse_extraction_json(raw).groups:
        seen = {}
        for item in group.items:
            refs = tuple(b.ground_evidence(doc, e) for e in item.evidence)
            if mode not in ("A", "C+") or b.decision(mode, doc, name, item, refs, seen):
                raise ValueError("Unverified")
            key = b.item_key(item)
            if key in seen:
                if seen[key] != item.assertion:
                    raise ValueError("Conflict")
                continue
            seen[key] = item.assertion
            if len(refs) > 1:
                blocks = [doc.index[r.block_id] for r in refs]
                if len(blocks) != 2 or blocks[0] == blocks[1]:
                    raise ValueError("Ambiguous regions")
                same = blocks[0].page == blocks[1].page
                if item.assertion == "conflicting":
                    page = doc.pages[blocks[0].page - 1].blocks
                    ctx = item.context
                    if same and abs(page.index(blocks[0]) - page.index(blocks[1])) != 1:
                        raise ValueError("Remote statements")
                    if not same and not (ctx.subject and ctx.time):
                        raise ValueError("Missing shared context")
                    prefix = "".join(
                        _text(x) + " " for x in (ctx.subject, ctx.time) if x
                    )
                    expected = {
                        prefix + p + _text(item.value) for p in ("có ", "không ")
                    }
                    if (
                        ctx.dose
                        or any(
                            _text(block.text) != _text(ref.source_text)
                            for block, ref in zip(blocks, refs, strict=True)
                        )
                        or {_text(block.text).rstrip(".") for block in blocks}
                        != expected
                    ):
                        raise ValueError("Unlinked conflict")
                elif (
                    not same
                    or b.candidate_rule(doc, name, item, refs)
                    or not (
                        (
                            name == "test_times"
                            and _linked_cells(doc, refs, _text(item.value))
                        )
                        or (
                            name == "medications"
                            and all(block.table is None for block in blocks)
                            and _text(blocks[1].text) == _text(item.value)
                        )
                    )
                ):
                    raise ValueError("Unlinked evidence")
            citations = [
                _merge_evidence([_citation_json(r, str(document_id))], document_id)
                for r in refs
            ]
            entry = TrialItem(
                value=_format_display_value(item.model_dump(), name),
                citation=citations[0],
                additional_citations=citations[1:],
            )
            sources = [
                ReportCitation(
                    documentId=c.document_id,
                    sourceText=c.source_text,
                    page=c.page,
                    rect=c.rect.model_dump(),
                )
                for c in [entry.citation, *entry.additional_citations]
            ]
            fact = TrialFact(
                group="lab_test_times" if name == "test_times" else name,
                value=entry.value,
                citation=sources[0],
                additional_citations=sources[1:],
            )
            output.append((entry, fact))
    return output


def select(record):
    events = [e for e in record["events"] if e["stage"] == "response"]
    if len(events) > record["request_count"]:
        raise ValueError("Attempt mismatch")
    raw = next((e["raw_text"] for e in events if e["schema"] == "accepted"), None)
    meta = {
        k: record.get(k)
        for k in ("elapsed_ms", "request_count", "status", "code", "http_status")
    }
    meta["tokens"] = [e.get("tokens") for e in events]
    return (
        raw,
        None if raw else ("invalid_response" if events else "provider_error"),
        meta,
    )


def compare():
    approved = approved_inputs()
    saved = json.loads((LIVE / "abc-plus-final.json").read_text(encoding="utf8"))[
        "modes"
    ]
    old = list(b.development(LIVE))
    new = []
    for n, row in enumerate(old):
        code = row["A"]["id"]
        for mode in ("A", "C+"):
            ref = saved[mode]["cases"][n]
            if any(
                row[mode][k] != ref[k]
                for k in (
                    "id",
                    "sha256",
                    "label_sha256",
                    "raw_sha256",
                    "status",
                    "items",
                )
            ):
                raise ValueError("Baseline drift " + code)
        if code not in approved:
            if row["A"]["status"] != "unsupported":
                raise ValueError("Unexpected cohort")
            new.append(row)
            continue
        data = read_input(code, approved)
        gold = json.loads((DEV / (code + ".json")).read_text(encoding="utf8"))["facts"]
        raw, status, meta = select(read_trial(code, approved))
        current = b.run_case(code, data, gold, raw, status)
        current["live"] = meta
        new.append(current)
        prior = b.recorded_case(data, LIVE / (code + ".diagnostics.json"))[0]
        for rows, text in ((row, prior), (current, raw)):
            for mode in ("A", "C+"):
                result = rows[mode]
                if result["status"] == "success":
                    try:
                        pairs = project(
                            b.parse_pdf(data),
                            text,
                            UUID(hex=result["sha256"][:32]),
                            mode,
                        )
                    except ValueError:
                        result["projection"] = "blocked"
                    else:
                        result["projection"] = [
                            1 + len(f.additional_citations) for _, f in pairs
                        ]
    paired = {
        a["A"]["id"]
        for a, c in zip(old, new, strict=True)
        if a["A"]["raw_sha256"] and c["A"]["raw_sha256"]
    }
    out = {
        "v3": b.live_summary(old),
        "v4": b.live_summary(new),
        "paired_ids": sorted(paired),
        "prompts": [
            digest(p.read_text(encoding="utf8").encode())
            for p in (_PROMPT.with_name("extraction_v3.txt"), PROMPT)
        ],
    }
    for name, records, mode in (
        ("E0", old, "A"),
        ("E1", old, "C+"),
        ("E2", new, "A"),
        ("E3", new, "C+"),
    ):
        rows = [r[mode] for r in records]
        out[name] = {
            "rows": rows,
            "all": b.summarize(rows),
            "readable": b.summarize([r for r in rows if r["id"] in approved]),
            "paired": b.summarize([r for r in rows if r["id"] in paired]),
        }
    return out


if __name__ == "__main__":
    print(json.dumps(compare(), ensure_ascii=True, indent=2))
