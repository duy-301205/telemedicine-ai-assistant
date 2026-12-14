import asyncio
import json
import logging
from pathlib import Path

import httpx2
from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from app.core.extraction_config import (
    DocumentNotApproved,
    ExtractionConfig,
    ExtractionConfigurationError,
    require_synthetic_approval,
)
from app.modules.documents.validation import ValidatedPdf

from .document_schema import ParsedDocument
from .extraction_schema import Groups, RawExtractionResult, parse_extraction_json
from .pdf_parser import UnsupportedDocument, parse_pdf

PROMPT_VERSION = "extraction_v1"
_PROMPT = Path(__file__).with_name("prompts") / f"{PROMPT_VERSION}.txt"

# These SDK diagnostics can include request headers or document text.
for name in ("google_genai", "google.genai", "httpx2", "httpcore2"):
    logger = logging.getLogger(name)
    logger.addHandler(logging.NullHandler())
    logger.propagate = False


class GeminiExtractionError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _structured_text(document: ParsedDocument) -> str:
    pages = []
    for page in document.pages:
        blocks = []
        for block in page.blocks:
            entry = {"block_id": block.id, "type": block.kind, "text": block.text}
            entry.update(
                (key, value)
                for key, value in (
                    ("heading_id", block.heading_id),
                    ("paragraph", block.paragraph),
                    ("table", block.table),
                    ("row", block.row),
                    ("column", block.column),
                )
                if value is not None
            )
            blocks.append(entry)
        pages.append({"page": page.number, "blocks": blocks})
    return json.dumps({"pages": pages}, ensure_ascii=False)


def _api_code(error: errors.APIError) -> str:
    if error.code == 429:
        # The HTTP status alone does not distinguish transient limits from exhausted quota.
        return "EXTRACTION_QUOTA"
    if error.code in (408, 504):
        return "EXTRACTION_TIMEOUT"
    if error.code in (400, 401, 403, 404):
        return "EXTRACTION_CONFIG"
    return "EXTRACTION_UNAVAILABLE"


class GeminiExtractionProvider:
    """One structured extraction attempt. T007 owns the cross-attempt deadline and retry."""

    def __init__(self, config: ExtractionConfig):
        if (
            config.provider != "gemini"
            or not config.api_key
            or not config.model
            or config.manifest is None
        ):
            raise ExtractionConfigurationError("Gemini configuration required")
        self._key = config.api_key
        self._model = config.model
        self._manifest = config.manifest
        self._timeout = config.timeout_seconds

    def _prepare(
        self, content: bytes, validated: ValidatedPdf | None
    ) -> ParsedDocument:
        require_synthetic_approval(content, self._manifest)
        return parse_pdf(content, validated=validated)

    async def extract(
        self,
        content: bytes,
        *,
        validated: ValidatedPdf | None = None,
        timeout_seconds: float | None = None,
    ) -> RawExtractionResult:
        timeout = (
            self._timeout
            if timeout_seconds is None
            else min(self._timeout, timeout_seconds)
        )
        if timeout <= 0:
            raise GeminiExtractionError("EXTRACTION_TIMEOUT")
        try:
            async with asyncio.timeout(timeout):
                document = await asyncio.to_thread(self._prepare, content, validated)
                request = _structured_text(document)
                instruction = _PROMPT.read_text(encoding="utf-8")
                await asyncio.to_thread(
                    require_synthetic_approval, content, self._manifest
                )
                async with genai.Client(
                    api_key=self._key.get_secret_value(),
                    vertexai=False,
                    http_options=types.HttpOptions(
                        base_url="https://generativelanguage.googleapis.com",
                        api_version="v1beta",
                        timeout=max(1, int(timeout * 1000)),
                        retry_options=types.HttpRetryOptions(attempts=1),
                        async_client_args={"trust_env": False},
                    ),
                ).aio as client:
                    response = await client.models.generate_content(
                        model=self._model,
                        contents=request,
                        config=types.GenerateContentConfig(
                            system_instruction=instruction,
                            response_mime_type="application/json",
                            response_json_schema=RawExtractionResult.model_json_schema(),
                            candidate_count=1,
                        ),
                    )
        except (TimeoutError, httpx2.TimeoutException):
            raise GeminiExtractionError("EXTRACTION_TIMEOUT") from None
        except errors.APIError as exc:
            raise GeminiExtractionError(_api_code(exc)) from None
        except httpx2.TransportError:
            raise GeminiExtractionError("EXTRACTION_UNAVAILABLE") from None
        except (DocumentNotApproved, UnsupportedDocument):
            raise
        except OSError:
            raise GeminiExtractionError("EXTRACTION_CONFIG") from None
        except ValueError:
            raise GeminiExtractionError("INVALID_EXTRACTION") from None

        candidates = response.candidates or []
        if (
            len(candidates) != 1
            or candidates[0].finish_reason != types.FinishReason.STOP
            or not response.text
        ):
            raise GeminiExtractionError("INVALID_EXTRACTION")
        try:
            result = parse_extraction_json(response.text)
        except (ValueError, RecursionError, ValidationError):
            raise GeminiExtractionError("INVALID_EXTRACTION") from None
        for group_name in Groups.model_fields:
            for item in getattr(result.groups, group_name).items:
                if any(
                    evidence.block_id not in document.index
                    for evidence in item.evidence
                ):
                    raise GeminiExtractionError("UNVERIFIED_SOURCE")
        return result
