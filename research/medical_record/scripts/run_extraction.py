"""Run MT1 on an approved synthetic PDF, independent of the web application."""

import argparse
import asyncio
import json
import sys
from dataclasses import asdict
from pathlib import Path

from starlette.exceptions import HTTPException

from app.core.extraction_config import (
    DocumentNotApproved,
    ExtractionConfigurationError,
    load_extraction_config,
)
from app.modules.documents.storage import MAX_PDF_BYTES
from app.modules.extraction.real_ai.pdf_parser import UnsupportedDocument
from app.modules.extraction.real_ai.pipeline import ExtractionPipeline, PipelineError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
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
        result = asyncio.run(pipeline.run(content))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as output:
            json.dump(asdict(result), output, ensure_ascii=False, indent=2)
            output.write("\n")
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
        print(
            f"{exc.code} requests={exc.request_count} elapsed_ms={exc.elapsed_ms}",
            file=sys.stderr,
        )
        return 4
    except OSError:
        print("LOCAL_FILE_ERROR", file=sys.stderr)
        return 2
    print(
        f"succeeded requests={result.metadata['request_count']} elapsed_ms={result.metadata['elapsed_ms']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
