"""FR14 scoped collection with pinned raster and measured Tesseract output."""

import argparse
import asyncio
import json
import os
from dataclasses import replace
from unittest.mock import patch

from app.core.extraction_config import (
    load_extraction_config,
    require_synthetic_approval,
)
from app.modules.extraction.provider import compute_pipeline_key
from app.modules.extraction.real_ai import ocr, parse_pdf
from app.modules.extraction.real_ai.gemini_provider import _PROMPT, _structured_text
from app.modules.extraction.real_ai.pipeline import (
    PARSER_VERSION,
    PIPELINE_VERSION,
    PROMPT_VERSION,
    SCHEMA_VERSION,
    ExtractionPipeline,
    PipelineError,
)
from PIL import Image
from prepare_dev import CASES, build
from prompt_trial import DEV, LIVE, MODEL, digest
from run_extraction import _experiment_path, _write_json

ROOT = _experiment_path(LIVE.parent / "ocr-fr14")
APPROVAL = "b3b434973fc9d83f382b9476c3352479e7a80b6a3aa7aec4aebc01bab919624f"
HASH = "c615f326f4b8e33bf09f9be884f10c958ae80089597ed5d9865b007dfb05aa64"
MANIFEST = ROOT / "manifest.local.json"


def raster(n):
    tsv = (ROOT / f"{n}-200.tsv").read_text(encoding="utf8") if n != 4 else None

    def recognize(image):
        with Image.open(ROOT / f"{n}-200.png") as original:
            if original.size != image.size or image.tobytes() != original.tobytes():
                raise ValueError("Render drift")
        return tsv

    return patch.object(ocr, "recognize", recognize)


def inputs():
    listing = (ROOT / "approval.md").read_bytes()
    if (
        digest(listing) != APPROVAL
        or digest(_PROMPT.read_text(encoding="utf8").encode()) != HASH
    ):
        raise ValueError("Approval drift")
    lines = listing.decode().splitlines()
    for n in (4, 20, 21, 22, 23, 24):
        code = f"DEV{n:03}"
        i = lines.index(code + ".pdf")
        data = (DEV / (code + ".pdf")).read_bytes()
        if data != build(n, *CASES[n - 1])[0] or digest(data) != lines[i + 1]:
            raise ValueError("Document drift")
        with raster(n):
            doc = parse_pdf(data)
        payload = _structured_text(doc)
        if payload != lines[i + 3] or digest(payload.encode()) != lines[i + 2]:
            raise ValueError("Input drift")
        yield n, code, data, doc


def collect():
    os.environ["MT1_OCR"] = "tesseract-vie"
    cases = list(inputs())
    config = replace(load_extraction_config(), manifest=MANIFEST)
    if (
        config.provider,
        config.model,
        config.thinking_level,
        config.timeout_seconds,
        config.max_retries,
    ) != ("gemini", MODEL, "low", 45, 1):
        raise ValueError("Config drift")
    manifest = {
        "version": 1,
        "documents": [
            {
                "sha256": digest(data),
                "synthetic_confirmed": True,
                "cloud_approved": True,
            }
            for _, _, data, _ in cases
        ],
    }
    if not MANIFEST.exists():
        _write_json(MANIFEST, manifest)
    if json.loads(MANIFEST.read_text()) != manifest:
        raise ValueError("Manifest mismatch")
    for n, code, data, doc in cases:
        require_synthetic_approval(data, MANIFEST)
        path = ROOT / (code + ".json")
        if path.exists():
            continue
        record = {
            "document_sha256": digest(data),
            "input_sha256": digest(_structured_text(doc).encode()),
            "model": MODEL,
            "prompt_sha256": HASH,
            "prompt_version": PROMPT_VERSION,
            "pipeline_version": PIPELINE_VERSION,
            "parser_version": PARSER_VERSION,
            "schema_version": SCHEMA_VERSION,
            "pipeline_key": compute_pipeline_key(config),
            "run_mode": "live",
            "thinking_level": "low",
            "max_retries": 1,
            "timeout_seconds": 45,
        }
        _write_json(ROOT / (code + ".started"), record)
        events = []
        with raster(n):
            pipe = ExtractionPipeline(config)
            original = pipe._provider._prepare

            def checked(
                content, validated, prepare=original, expected=record["input_sha256"]
            ):
                parsed = prepare(content, validated)
                if digest(_structured_text(parsed).encode()) != expected:
                    raise ValueError("Input drift")
                return parsed

            pipe._provider._prepare = checked
            try:
                result = asyncio.run(pipe.run(data, diagnostics=events))
                record.update(result.metadata, status=result.status)
            except PipelineError as exc:
                record.update(
                    status="partial" if exc.partial else "failed",
                    code=exc.code,
                    request_count=exc.request_count,
                    elapsed_ms=exc.elapsed_ms,
                )
        record["events"] = events
        _write_json(path, record, redact=config.api_key.get_secret_value())
        print(
            code,
            record["request_count"],
            record["status"],
            record.get("code"),
            record["elapsed_ms"],
        )
        if record.get("code") in ("EXTRACTION_CONFIG", "EXTRACTION_QUOTA"):
            break


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--collect-approved", action="store_true", required=True)
    parser.parse_args()
    collect()
