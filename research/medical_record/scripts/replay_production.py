"""FR14 offline production replay. No Gemini client call or new allowlist entry."""

import argparse
import asyncio
import json
import os
from collections import Counter
from contextlib import nullcontext
from datetime import UTC, datetime
from math import ceil
from uuid import uuid4

from app.core.extraction_config import ExtractionConfig
from app.modules.extraction.provider import ExtractionResult, adapt_grounded_groups
from app.modules.extraction.real_ai import parse_pdf
from app.modules.extraction.real_ai.gemini_provider import _PROMPT, _structured_text
from app.modules.extraction.real_ai.pipeline import ExtractionPipeline
from app.modules.extraction.router import ExtractionSuccess
from app.modules.extraction.service import _validate_result
from app.modules.reports.sources import _medical
from benchmark_semantic import evaluate, summarize
from fr14_trial import HASH, MANIFEST, ROOT, inputs, raster
from prompt_trial import (
    DEV,
    LIVE,
    MODEL,
    TRIAL,
    approved_inputs,
    digest,
    read_input,
    read_trial,
)
from pydantic import SecretStr


async def run(*, write_results=True, fr17=False):
    if fr17:
        from fr17_trial import compare_v4

        counts = {mode: Counter() for mode in "ABC"}
        warnings = Counter()
        write_results = False
    approved = approved_inputs()
    control = json.loads((TRIAL / "comparison.json").read_text(encoding="utf8"))
    if digest(_PROMPT.read_text(encoding="utf8").encode()) != control["prompts"][1]:
        raise ValueError("Prompt drift")
    pipe = ExtractionPipeline(
        ExtractionConfig(
            "gemini",
            SecretStr("offline"),
            MODEL,
            LIVE / "manifest.local.json",
            45,
            1,
            "low",
        )
    )
    os.environ["MT1_OCR"] = "tesseract-vie"
    new = {code: (n, data, doc) for n, code, data, doc in inputs()}
    scanner = ExtractionPipeline(
        ExtractionConfig("gemini", SecretStr("offline"), MODEL, MANIFEST, 45, 1, "low")
    )
    total = regions = 0
    rows = []
    for code in sorted(set(approved) | set(new)):
        gold = json.loads((DEV / (code + ".json")).read_text(encoding="utf8"))["facts"]
        ref = next(row for row in control["E3"]["rows"] if row["id"] == code)
        if digest(json.dumps(gold, sort_keys=True).encode()) != ref["label_sha256"]:
            raise ValueError("Label drift")
        if code in new:
            n, data, doc = new[code]
            record = json.loads((ROOT / (code + ".json")).read_text(encoding="utf8"))
            if (
                record["input_sha256"] != digest(_structured_text(doc).encode())
                or record["document_sha256"] != digest(data)
                or record["prompt_sha256"] != HASH
                or record["model"] != MODEL
            ):
                raise ValueError("Input drift")
        else:
            data = read_input(code, approved)
            doc = parse_pdf(data)
            record = read_trial(code, approved)
        row = {
            "id": code,
            "items": [],
            "gold": Counter(f["group"] for f in gold),
            "offline_ms": 0,
            "elapsed_ms": record["elapsed_ms"],
            "requests": record["request_count"],
        }
        rows.append(row)
        if record.get("code") == "EXTRACTION_UNAVAILABLE":
            row["status"] = "provider_error"
            continue
        response = next(
            e
            for e in record["events"]
            if e["stage"] == "response" and e["schema"] == "accepted"
        )
        if code in approved and (
            ref["status"] != "success"
            or digest(response["raw_text"].encode()) != ref["raw_sha256"]
        ):
            raise ValueError("Control drift")
        with raster(n) if code in new else nullcontext():
            result = await (scanner if code in new else pipe).run(data, replay=response)
        row.update(
            offline_ms=result.metadata["elapsed_ms"],
            status=result.status.replace("succeeded", "success"),
            items=evaluate(doc, response["raw_text"], gold, "B"),
        )
        if result.metadata["request_count"] or result.status != "succeeded":
            raise ValueError(code)
        if fr17:
            for event in compare_v4(doc, response["raw_text"]):
                for mode, counter in counts.items():
                    counter[event[mode] or "accepted"] += 1
                warnings.update(event["warnings"])
        ident = uuid4()
        adapted = adapt_grounded_groups(result.groups, ident)
        checked = _validate_result(
            ExtractionResult("gemini", "succeeded", adapted),
            ident,
            len(doc.pages),
            data,
        )
        groups = ExtractionSuccess(
            document_id=ident, source="gemini", status="succeeded", groups=checked
        ).model_dump(mode="json")["groups"]
        report = _medical(
            {
                "document_id": ident,
                "extraction_status": "succeeded",
                "groups": groups,
                "page_count": len(doc.pages),
                "extraction_updated": datetime.now(UTC),
                "extraction_provider": "gemini",
                "extraction_pipeline_key": "a" * 64,
                "document_digest": digest(data),
            }
        )
        actual = []
        for g, group in result.groups.items():
            for i in group["items"]:
                actual.append(
                    {
                        "group": g,
                        "value": i["value"],
                        "assertion": i["assertion"],
                        "context": i["context"],
                        "evidence": [
                            {"page": e["page"], "quote": e["source_text"]}
                            for e in i["evidence"]
                        ],
                    }
                )
        if sorted(json.dumps(f, sort_keys=True) for f in actual) != sorted(
            json.dumps(f, sort_keys=True) for f in gold
        ):
            raise ValueError("Mismatch " + code)
        citations = [
            [(c.page, c.sourceText) for c in [f.citation, *f.additional_citations]]
            for f in report.facts
        ]
        if sorted(citations) != sorted(
            [[(e["page"], e["quote"]) for e in f["evidence"]] for f in gold]
        ):
            raise ValueError("Report drift " + code)
        total += len(report.facts)
        regions += sum(map(len, citations))
        print(code, len(report.facts))
    print("Cases, facts, regions", len(rows), total, regions)
    if fr17:
        print("FR17 per-item v4", counts, "C warnings", warnings)
        print("FR17 cases", Counter(r["status"] for r in rows))
    stats = {}
    for name, subset in (
        ("native", rows[:19]),
        ("scan", rows[19:22]),
        ("hybrid", rows[22:]),
        ("all", rows),
        ("new", [r for r in rows if r["id"] in new]),
    ):
        stats[name] = summarize(subset)
        times = sorted(r["elapsed_ms"] for r in subset)
        stats[name]["recorded_latency_ms"] = [
            times[ceil(len(times) * p) - 1] for p in (0.5, 0.95)
        ]
        stats[name]["requests"] = sum(r["requests"] for r in subset)
        print(
            name,
            stats[name]["micro"],
            stats[name]["normalized"]["micro"]["f1"],
            stats[name]["recorded_latency_ms"],
        )
    print(stats["all"]["groups"], stats["all"]["evidence_complete_rate"])
    if not write_results:
        return
    (ROOT / "results.json").write_text(
        json.dumps({"rows": rows, "metrics": stats}, indent=2), encoding="utf8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true")
    parser.add_argument(
        "--fr17", action="store_true", help="Read-only v4 item comparison"
    )
    args = parser.parse_args()
    asyncio.run(run(write_results=not args.no_write, fr17=args.fr17))
