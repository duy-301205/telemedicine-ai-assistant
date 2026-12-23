"""Run MT1 on an approved synthetic PDF, independent of the web application."""

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path

from app.core.extraction_config import (
    DocumentNotApproved,
    ExtractionConfigurationError,
    load_extraction_config,
    require_synthetic_approval,
)
from app.modules.documents.storage import MAX_PDF_BYTES
from app.modules.extraction.provider import compute_pipeline_key
from app.modules.extraction.real_ai.gemini_provider import PROMPT_VERSION
from app.modules.extraction.real_ai.pdf_parser import UnsupportedDocument
from app.modules.extraction.real_ai.pipeline import (
    PARSER_VERSION,
    PIPELINE_VERSION,
    SCHEMA_VERSION,
    ExtractionPipeline,
    PipelineError,
)
from cryptography.fernet import Fernet, InvalidToken
from starlette.exceptions import HTTPException

_EXPERIMENTS = Path(__file__).resolve().parents[1] / "experiments"


def _cipher() -> Fernet:
    return Fernet(os.environ["MT1_DIAGNOSTICS_KEY"].encode("ascii"))


def _expiry() -> int:
    expiry = int(os.environ["MT1_DIAGNOSTICS_EXPIRES_AT"])
    if expiry <= time.time():
        raise ValueError("Research window closed")
    return expiry


def _save_capture(path: Path, record: dict, *, redact: str) -> None:
    # Never write plaintext diagnostics, even to a temporary file.
    payload = json.dumps(record, ensure_ascii=False).replace(redact, "<redacted>")
    clean = json.loads(payload)
    for event in clean["events"]:
        if isinstance(event.get("raw_text"), str):
            event["raw_sha256"] = hashlib.sha256(event["raw_text"].encode()).hexdigest()
    clean["expires_at"] = _expiry()
    token = _cipher().encrypt(json.dumps(clean, ensure_ascii=False).encode())
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(
        path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600
    )
    with os.fdopen(fd, "wb") as stream:
        stream.write(token)


def _decrypt_capture(path: Path) -> dict:
    try:
        return json.loads(_cipher().decrypt(_experiment_path(path).read_bytes()))
    except InvalidToken:
        raise ValueError("Invalid research capture") from None


def _read_capture(path: Path) -> dict:
    record = _decrypt_capture(path)
    if time.time() >= record["expires_at"]:
        raise ValueError("Expired research capture")
    for event in record["events"]:
        if isinstance(event.get("raw_text"), str) and (
            hashlib.sha256(event["raw_text"].encode()).hexdigest()
            != event["raw_sha256"]
        ):
            raise ValueError("Response digest mismatch")
    return record


def _experiment_path(path: Path) -> Path:
    root = _EXPERIMENTS.resolve()
    resolved = path.resolve()
    if root != _EXPERIMENTS or not resolved.is_relative_to(root) or resolved == root:
        raise ValueError("Research artifact must be inside experiments")
    return resolved


def _write_json(path: Path, value: dict, *, redact: str = "") -> None:
    text = json.dumps(value, ensure_ascii=False, indent=2)
    if redact:
        text = text.replace(redact, "<redacted>")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as output:
        output.write(text + "\n")


def read_record(
    path: Path,
    digest: str,
    model: str,
    *,
    prompt=PROMPT_VERSION,
    parser=PARSER_VERSION,
    pipeline_key=None,
) -> dict:
    path = _experiment_path(path)
    # Historical FR11 benchmark fixtures have no encrypted envelope.
    with path.open("rb") as source:
        legacy = source.read(1) == b"{"
    if legacy and pipeline_key is not None:
        raise ValueError("CLI requires encrypted diagnostics")
    previous = (
        json.loads(path.read_text(encoding="utf-8")) if legacy else _read_capture(path)
    )
    if pipeline_key is not None and (
        previous["pipeline_key"] != pipeline_key
        or previous["pipeline_version"] != PIPELINE_VERSION
    ):
        raise ValueError("Pipeline drift")
    if (
        previous.get("document_sha256") != digest
        or previous.get("run_mode") != "live"
        or previous.get("model") != model
        or previous.get("prompt_version") != prompt
        or previous.get("parser_version") != parser
        or previous.get("schema_version") != SCHEMA_VERSION
    ):
        raise ValueError("Replay source does not match")
    return previous


def read_replay(
    path: Path,
    digest: str,
    model: str,
    *,
    prompt=PROMPT_VERSION,
    parser=PARSER_VERSION,
    pipeline_key=None,
) -> dict:
    """Only replay one complete response tied to the selected document and baseline."""
    previous = read_record(
        path, digest, model, prompt=prompt, parser=parser, pipeline_key=pipeline_key
    )
    attempts = [e for e in previous["events"] if e["stage"] == "response"]
    if len(attempts) != 1 or attempts[0]["schema"] != "accepted":
        raise ValueError("Replay requires one complete structured response")
    return attempts[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument(
        "--purge-expired", type=Path, help="Remove one expired encrypted capture"
    )
    parser.add_argument(
        "--diagnostics-out", type=Path, help="Opt in to local research diagnostics"
    )
    parser.add_argument(
        "--replay-from",
        type=Path,
        help="Replay a stored live research response offline",
    )
    args = parser.parse_args(argv)
    if args.purge_expired:
        if any((args.pdf, args.out, args.diagnostics_out, args.replay_from)):
            parser.error("Use --purge-expired alone")
        try:
            path = _experiment_path(args.purge_expired)
            if path != args.purge_expired.absolute():
                raise ValueError("Aliases are not allowed")
            record = _decrypt_capture(path)
            if not (
                isinstance(record.get("events"), list)
                and type(record["expires_at"]) is int
                and record["expires_at"] <= time.time()
            ):
                raise ValueError("Not expired")
            path.unlink()
        except (OSError, KeyError, ValueError, TypeError):
            print("PURGE_REFUSED", file=sys.stderr)
            return 2
        return 0
    if not args.pdf or not args.out:
        parser.error("--pdf and --out are required for extraction")
    diagnostics = [] if args.diagnostics_out else None
    diagnostic_path = None
    replay = None
    try:
        config = load_extraction_config()
        pipeline = ExtractionPipeline(config)
        with args.pdf.open("rb") as file:
            content = file.read(MAX_PDF_BYTES + 1)
        if len(content) > MAX_PDF_BYTES:
            raise HTTPException(413, "PDF_TOO_LARGE")
        if args.out.exists():
            print("OUTPUT_EXISTS", file=sys.stderr)
            return 2
        if args.diagnostics_out or args.replay_from:
            require_synthetic_approval(content, config.manifest)
        if args.diagnostics_out:
            _cipher()
            _expiry()
            diagnostic_path = _experiment_path(args.diagnostics_out)
            if diagnostic_path.exists() or diagnostic_path == args.out.resolve():
                raise ValueError("Diagnostics output already exists or aliases result")
        digest = hashlib.sha256(content).hexdigest()
        if args.replay_from:
            replay = read_replay(
                args.replay_from,
                digest,
                config.model,
                pipeline_key=compute_pipeline_key(config),
            )
        result = asyncio.run(
            pipeline.run(content, diagnostics=diagnostics, replay=replay)
        )
        _write_json(args.out, asdict(result))
    except ExtractionConfigurationError:
        print("EXTRACTION_CONFIG", file=sys.stderr)
        return 2
    except DocumentNotApproved:
        print("EXTRACTION_NOT_ALLOWED", file=sys.stderr)
        return 3
    except UnsupportedDocument:
        print("UNSUPPORTED_DOCUMENT", file=sys.stderr)
        return 3
    except HTTPException as exc:
        print(exc.detail, file=sys.stderr)
        return 3
    except PipelineError as exc:
        details = ""
        if exc.http_status is not None:
            details += f" http_status={exc.http_status}"
        if exc.exception_type is not None:
            details += f" exception_type={exc.exception_type}"
        print(
            f"{exc.code} requests={exc.request_count} elapsed_ms={exc.elapsed_ms}{details}",
            file=sys.stderr,
        )
        if diagnostic_path is not None:
            try:
                _save_capture(
                    diagnostic_path,
                    {
                        "status": "rejected",
                        "code": exc.code,
                        "document_sha256": digest,
                        "run_mode": "replay" if replay else "live",
                        "model": config.model,
                        "prompt_version": PROMPT_VERSION,
                        "pipeline_version": PIPELINE_VERSION,
                        "pipeline_key": compute_pipeline_key(config),
                        "parser_version": PARSER_VERSION,
                        "schema_version": SCHEMA_VERSION,
                        "elapsed_ms": exc.elapsed_ms,
                        "request_count": exc.request_count,
                        "http_status": exc.http_status,
                        "exception_type": exc.exception_type,
                        "events": diagnostics,
                    },
                    redact=config.api_key.get_secret_value(),
                )
            except (OSError, ValueError, KeyError):
                print("DIAGNOSTIC_WRITE_ERROR", file=sys.stderr)
        return 4
    except (ValueError, KeyError, TypeError):
        print("INVALID_RESEARCH_ARTIFACT", file=sys.stderr)
        return 2
    except OSError:
        print("LOCAL_FILE_ERROR", file=sys.stderr)
        return 2
    if diagnostic_path is not None:
        try:
            _save_capture(
                diagnostic_path,
                {
                    "status": "accepted",
                    **result.metadata,
                    "pipeline_key": compute_pipeline_key(config),
                    "events": diagnostics,
                },
                redact=config.api_key.get_secret_value(),
            )
        except (OSError, ValueError, KeyError):
            print("DIAGNOSTIC_WRITE_ERROR", file=sys.stderr)
            return 2
    print(
        f"succeeded requests={result.metadata['request_count']} elapsed_ms={result.metadata['elapsed_ms']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
