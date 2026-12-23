"""Single-case research pilot. Network requires explicit choice. No raw persistence."""

import argparse
import asyncio
import hashlib
import json
import time
from collections import Counter
from pathlib import Path

from app.core.extraction_config import (
    load_extraction_config,
    require_synthetic_approval,
)
from app.modules.documents.validation import validate_pdf
from app.modules.extraction.real_ai.extraction_schema import RawExtractionResult
from app.modules.extraction.real_ai.gemini_provider import (
    GeminiExtractionProvider,
    _structured_text,
)
from fr17_trial import PROMPT, PROMPT_5_1, Response, compare_v4, evaluate
from google import genai
from google.genai import errors, types

PDF = Path(__file__).resolve().parents[1] / "pdfs/CTSN_Dien_tu.pdf"
SHA = "10fd4f8612ab9dc90a9c066a5144dca9eff8b2e2c3bc46c63bd23e7af430e2fc"


def summary(doc, raw, version):
    if version == "v4":
        events = compare_v4(doc, raw)
        return {
            field: dict(
                Counter(e["A"] or "accepted" for e in events if e["group"] == field)
            )
            for field in RawExtractionResult.model_fields[
                "groups"
            ].annotation.model_fields
        }
    results = evaluate(doc, raw, complete=True)
    counts = {
        k: {
            "status": f["status"],
            "kept": len(f["accepted"]),
            "issues": f["issues"],
            "warnings": dict(Counter(w for _, _, ws in f["accepted"] for w in ws)),
        }
        for k, f in results.items()
    }
    # Only boolean checks against the predeclared synthetic reference, never model text.
    checks = {}
    for n, (name, form, dose, route) in enumerate(
        [
            ("Partamol", "500mg", "1 viên/lần", None),
            ("Cefuroxime", "500mg", "1 viên/lần", None),
            ("Natri clorid", "0,9%-500ml", "1 chai/lần", "truyền tĩnh mạch"),
        ],
        10,
    ):
        checks[n] = []
        for item, refs, ws in results["medications"]["accepted"]:
            if item.value.casefold() == name.casefold():
                checks[n].append(
                    {
                        "ordered": item.status == "ordered",
                        "present": item.assertion == "present",
                        "formulation": item.formulation == form,
                        "dose": item.context.dose == dose,
                        "frequency": item.frequency == "1 lần/ngày",
                        "route": item.route == route,
                        "sources": any(
                            r.block_id == "P5-B009"
                            and "điều trị cụ thể" in r.source_text.casefold()
                            for r in refs
                        )
                        and any(
                            r.block_id == f"P5-B{n:03}"
                            and name.casefold() in r.source_text.casefold()
                            for r in refs
                        ),
                        "clean": not ws,
                    }
                )
    passed = all(
        len(matches) == 1 and all(matches[0].values()) for matches in checks.values()
    )
    return {
        "fields": counts,
        "reference_checks": checks,
        "medication_reference_passed": passed,
    }


async def attempt(config, data, version, stats, *, live=False):
    if version not in ("v4", "v5", "v5.1") or hashlib.sha256(data).hexdigest() != SHA:
        raise ValueError("Invalid pilot input")
    if config.model != "gemini-3.5-flash-lite" or config.thinking_level != "low":
        raise ValueError("Pilot configuration drift")
    provider = GeminiExtractionProvider(config)
    limit = min(45, config.timeout_seconds)
    async with asyncio.timeout(limit) as deadline:
        doc = await provider.prepare_document(data, validated=validate_pdf(data))
        if len(doc.pages) != 5 or not all(p.blocks for p in doc.pages):
            raise ValueError("Unexpected coverage")
        text = _structured_text(doc)
        prompt, schema = (
            (provider.prompt_path.read_text(encoding="utf8"), RawExtractionResult)
            if version == "v4"
            else (PROMPT if version == "v5" else PROMPT_5_1, Response)
        )
        params = types.GenerateContentConfig(
            system_instruction=prompt,
            response_mime_type="application/json",
            response_json_schema=schema.model_json_schema(),
            candidate_count=1,
            thinking_config=types.ThinkingConfig(thinking_level="LOW"),
        )
        for k, s in (
            ("input", text),
            ("prompt", prompt),
            ("schema", json.dumps(params.response_json_schema, sort_keys=True)),
        ):
            stats[k + "_sha256"] = hashlib.sha256(s.encode()).hexdigest()
        if not live:
            return
        remaining = deadline.when() - asyncio.get_running_loop().time()
        if remaining <= 0:
            raise TimeoutError
        opts = types.HttpOptions(
            base_url="https://generativelanguage.googleapis.com",
            api_version="v1beta",
            timeout=max(1, int(remaining * 1000)),
            retry_options=types.HttpRetryOptions(attempts=1),
            async_client_args={"trust_env": False},
        )
        async with genai.Client(
            api_key=config.api_key.get_secret_value(), vertexai=False, http_options=opts
        ).aio as client:
            require_synthetic_approval(data, config.manifest)
            stats["requests"] += 1
            response = await client.models.generate_content(
                model=config.model, contents=text, config=params
            )
        usage = response.usage_metadata
        if usage:
            stats["tokens"] = [
                usage.prompt_token_count,
                usage.candidates_token_count,
                usage.total_token_count,
            ]
        if (
            len(response.candidates or []) != 1
            or response.candidates[0].finish_reason != types.FinishReason.STOP
            or not response.text
        ):
            raise ValueError("Incomplete response")
        result = summary(doc, response.text, version)
        if asyncio.get_running_loop().time() >= deadline.when():
            raise TimeoutError
        stats["result"] = result


async def main(live, *, followup=False):
    config = load_extraction_config()
    data = PDF.read_bytes()
    failed = False
    versions = ("v5.1",) if followup else ("v4", "v5")
    for version in versions if live else ("v4", "v5", "v5.1"):
        stats = {"version": version, "requests": 0}
        start = time.monotonic()
        try:
            await attempt(config, data, version, stats, live=live)
        except errors.APIError as exc:
            stats["http"] = exc.code
        except Exception as exc:  # noqa: BLE001 - never expose SDK payloads at the CLI boundary
            stats["error"] = type(exc).__name__
        stats["seconds"] = round(time.monotonic() - start, 2)
        print(json.dumps(stats), flush=True)
        if "http" in stats or "error" in stats:
            failed = True
            if not stats["requests"] or "http" in stats:
                break
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--live-pair",
        action="store_true",
        help="Requires separate authorization for both requests",
    )
    mode.add_argument(
        "--live-v51", action="store_true", help="Only one authorized v5.1 attempt"
    )
    args = parser.parse_args()
    raise SystemExit(
        asyncio.run(main(args.live_pair or args.live_v51, followup=args.live_v51))
    )
