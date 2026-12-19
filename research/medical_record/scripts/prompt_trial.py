"""FR13. Offline unless an explicitly authorized collection stage is selected."""

import argparse
import asyncio
import hashlib
import json
from dataclasses import replace
from pathlib import Path

from app.core.extraction_config import (
    load_extraction_config,
    require_synthetic_approval,
)
from app.modules.extraction.provider import compute_pipeline_key
from app.modules.extraction.real_ai import parse_pdf
from app.modules.extraction.real_ai.gemini_provider import (
    _structured_text,
)
from app.modules.extraction.real_ai.pipeline import (
    SCHEMA_VERSION,
    ExtractionPipeline,
    PipelineError,
)
from benchmark_semantic import (
    BASELINE_KEY,
    DEV,
    LIVE,
    MODEL,
    PARSER_VERSION,
    PIPELINE_VERSION,
)
from run_extraction import _experiment_path, _write_json

TRIAL = LIVE.parent / "mt1-prompt-first"
PILOT = ("DEV012", "DEV013", "DEV015", "DEV016", "DEV019")
APPROVAL = "13c6b13b49ef2037e0d3b78f2288cf5940106ade337c54a0da1c232bf73157d9"
PROMPT = Path(__file__).with_name("extraction_v4_candidate.txt")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def approved_inputs():
    listing = (LIVE.parent / "mt1-24-approval.md").read_bytes()
    if digest(listing) != APPROVAL:
        raise ValueError("Approval mismatch")
    result = {}
    for line in listing.decode().splitlines():
        if line.startswith("| DEV"):
            _, name, sha, _, payload, _ = line.split("|")
            result[Path(name.strip()).stem] = (sha.strip(" `"), payload.strip(" `"))
    if len(result) != 18:
        raise ValueError("Wrong cohort")
    return result


def read_input(code, approved):
    sha, source = approved[code]
    data = (DEV / (code + ".pdf")).read_bytes()
    require_synthetic_approval(data, LIVE / "manifest.local.json")
    if (
        digest(data) != sha
        or digest(_structured_text(parse_pdf(data)).encode()) != source
    ):
        raise ValueError("Input drift")
    return data


def metadata(approved_pair):
    return {
        "document_sha256": approved_pair[0],
        "input_sha256": approved_pair[1],
        "model": MODEL,
        "thinking_level": "low",
        "timeout_seconds": 45,
        "max_retries": 1,
        "parser_version": PARSER_VERSION,
        "schema_version": SCHEMA_VERSION,
        "pipeline_version": PIPELINE_VERSION,
        "baseline_key": BASELINE_KEY,
        "prompt_version": "extraction_v4_candidate",
        "prompt_sha256": digest(PROMPT.read_text(encoding="utf8").encode()),
        "run_mode": "live",
    }


def run_trial(config, data):
    pipe = ExtractionPipeline(config)
    pipe._provider.prompt_path = PROMPT
    events = []
    try:
        result = asyncio.run(pipe.run(data, diagnostics=events))
    except PipelineError as exc:
        return {
            "status": "rejected",
            "code": exc.code,
            "http_status": exc.http_status,
            "exception_type": exc.exception_type,
            "elapsed_ms": exc.elapsed_ms,
            "request_count": exc.request_count,
            "events": events,
        }
    return {
        "status": "accepted",
        "elapsed_ms": result.metadata["elapsed_ms"],
        "request_count": result.metadata["request_count"],
        "events": events,
    }


def read_trial(code, approved):
    record = json.loads(
        _experiment_path(TRIAL / (code + ".json")).read_text(encoding="utf8")
    )
    if any(
        record.get(k) != v for k, v in metadata(approved[code]).items()
    ) or record.get("request_count") not in (1, 2):
        raise ValueError("Artifact mismatch")
    return record


def collect(stage):
    approved = approved_inputs()
    config = replace(load_extraction_config(), manifest=LIVE / "manifest.local.json")
    if compute_pipeline_key(config) != BASELINE_KEY:
        raise ValueError("Expected FR11 configuration")
    folder = _experiment_path(TRIAL)
    folder.mkdir(exist_ok=True)
    if stage == "remaining":
        for code in PILOT:
            read_trial(code, approved)
    for code, pair in approved.items():
        if (stage == "pilot") != (code in PILOT):
            continue
        data = read_input(code, approved)
        dest = folder / (code + ".json")
        if dest.exists():
            read_trial(code, approved)
            continue
        meta = metadata(pair)
        # Reserve before the network call. Never resend after a crash.
        _write_json(folder / (code + ".started"), meta)
        record = meta | run_trial(config, data)
        _write_json(dest, record, redact=config.api_key.get_secret_value())
        print(
            code,
            record["request_count"],
            record.get("code", "OK"),
            record["elapsed_ms"],
            flush=True,
        )
        if record.get("code") in ("EXTRACTION_CONFIG", "EXTRACTION_QUOTA"):
            break


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", choices=("pilot", "remaining"), required=True)
    args = parser.parse_args()
    try:
        collect(args.collect)
    except (ValueError, OSError, KeyError, TypeError):
        raise SystemExit("Preflight or artifact failure") from None
