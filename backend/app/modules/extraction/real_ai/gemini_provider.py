import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Event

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
from .pdf_parser import UnsupportedDocument, cancel_parse, parse_pdf

PROMPT_VERSION = "extraction_v4"
_PROMPT = Path(__file__).with_name("prompts") / f"{PROMPT_VERSION}.txt"

# These SDK diagnostics can include request headers or document text.
for name in ("google_genai", "google.genai", "httpx2", "httpcore2"):
    logger = logging.getLogger(name)
    logger.addHandler(logging.NullHandler())
    logger.propagate = False


class GeminiExtractionError(RuntimeError):
    def __init__(
        self,
        code: str,
        retry_after: float = 0,
        *,
        http_status: int | None = None,
        exception_type: str | None = None,
    ):
        self.code = code
        self.retry_after = retry_after
        self.http_status = http_status
        self.exception_type = exception_type
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class Attempt:
    result: RawExtractionResult
    model_version: str | None
    tokens: dict[str, int] | None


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
        payload = error.details
        detail = payload.get("error", {}) if isinstance(payload, dict) else {}
        entries = detail.get("details", []) if isinstance(detail, dict) else []
        if isinstance(entries, list):
            kinds = [entry for entry in entries if isinstance(entry, dict)]
            if not any(
                d.get("@type") == "type.googleapis.com/google.rpc.QuotaFailure"
                for d in kinds
            ) and any(
                d.get("@type") == "type.googleapis.com/google.rpc.ErrorInfo"
                and d.get("reason") == "RATE_LIMIT_EXCEEDED"
                for d in kinds
            ):
                return "EXTRACTION_RATE_LIMIT"
        return "EXTRACTION_QUOTA"
    if error.code in (408, 504):
        return "EXTRACTION_TIMEOUT"
    if error.code in (400, 401, 403, 404):
        return "EXTRACTION_CONFIG"
    return (
        "EXTRACTION_UNAVAILABLE"
        if error.code in (500, 502, 503)
        else "EXTRACTION_CONFIG"
    )


def _retry_after(error: errors.APIError) -> float:
    # Honor delta-seconds. Unknown Retry-After formats conservatively disable retry.
    header = (
        error.response.headers.get("Retry-After")
        if error.response is not None
        else None
    )
    if header is None:
        return 0
    if header.isascii() and header.isdecimal() and len(header) <= 8:
        return float(header)
    return float("inf")


class GeminiExtractionProvider:
    """One structured extraction attempt. T007 owns the cross-attempt deadline and retry."""

    prompt_path = _PROMPT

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
        self._thinking_level = config.thinking_level

    def _prepare(
        self, content: bytes, validated: ValidatedPdf | None
    ) -> ParsedDocument:
        require_synthetic_approval(content, self._manifest)
        return parse_pdf(content, validated=validated)

    async def prepare_document(
        self, content: bytes, validated: ValidatedPdf | None
    ) -> ParsedDocument:
        stop = Event()
        token = cancel_parse.set(stop)
        try:
            return await asyncio.to_thread(self._prepare, content, validated)
        finally:
            stop.set()
            cancel_parse.reset(token)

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
        try:
            async with asyncio.timeout(timeout):
                document = await self.prepare_document(content, validated)
                attempt = await self._extract_prepared(
                    content, document, timeout_seconds=timeout
                )
        except TimeoutError:
            raise GeminiExtractionError("EXTRACTION_TIMEOUT") from None
        for name in Groups.model_fields:
            for item in getattr(attempt.result.groups, name).items:
                if any(ref.block_id not in document.index for ref in item.evidence):
                    raise GeminiExtractionError("UNVERIFIED_SOURCE")
        return attempt.result

    async def _extract_prepared(
        self,
        content: bytes,
        document: ParsedDocument,
        *,
        timeout_seconds: float | None = None,
        repair_groups: tuple[str, ...] = (),
        on_request: Callable[[], None] | None = None,
        on_response: Callable[[dict], None] | None = None,
    ) -> Attempt:
        try:
            instruction = self.prompt_path.read_text(encoding="utf-8")
            if repair_groups:
                groups = ", ".join(repair_groups)
                instruction += (
                    f"\nKiểm tra lại bằng chứng và ngữ nghĩa của các nhóm: {groups}."
                    " Điền các nhóm còn lại bằng not_mentioned và items rỗng."
                )
        except OSError:
            raise GeminiExtractionError("EXTRACTION_CONFIG") from None
        response = await self._generate(
            content,
            document,
            instruction,
            RawExtractionResult.model_json_schema(),
            timeout_seconds,
            on_request,
        )
        usage = response.usage_metadata
        tokens = None
        if usage is not None:
            tokens = {
                key: value
                for key, value in (
                    ("input", usage.prompt_token_count),
                    ("output", usage.candidates_token_count),
                    ("thinking", usage.thoughts_token_count),
                    ("total", usage.total_token_count),
                )
                if value is not None
            } or None
        candidates = response.candidates or []
        text = response.text
        if (
            len(candidates) != 1
            or candidates[0].finish_reason != types.FinishReason.STOP
            or not text
        ):
            if on_response is not None:
                on_response(
                    {
                        "raw_text": text,
                        "schema": "not_checked",
                        "model_version": response.model_version,
                        "tokens": tokens,
                    }
                )
            raise GeminiExtractionError("INVALID_EXTRACTION")
        try:
            result = parse_extraction_json(text)
        except (ValueError, RecursionError, ValidationError) as exc:
            if on_response is not None:
                # Never log arbitrary keys or input supplied by the model.
                locations = []
                if isinstance(exc, ValidationError):
                    for error in exc.errors(include_input=False, include_context=False):
                        match error["loc"]:
                            case ("groups", name, "items", int(index), *_) if (
                                name in Groups.model_fields
                            ):
                                locations.append((name, index))
                on_response(
                    {
                        "raw_text": text,
                        "schema": "rejected",
                        "invalid_items": list(dict.fromkeys(locations)),
                        "model_version": response.model_version,
                        "tokens": tokens,
                    }
                )
            raise GeminiExtractionError("INVALID_EXTRACTION") from None
        if on_response is not None:
            on_response(
                {
                    "raw_text": text,
                    "schema": "accepted",
                    "parsed": result.model_dump(),
                    "model_version": response.model_version,
                    "tokens": tokens,
                }
            )
        return Attempt(result, response.model_version, tokens)

    async def _generate(
        self,
        content,
        document,
        instruction,
        schema,
        timeout_seconds,
        on_request,
        *,
        repair_data=None,
    ):
        timeout = (
            self._timeout
            if timeout_seconds is None
            else min(self._timeout, timeout_seconds)
        )
        if timeout <= 0:
            raise GeminiExtractionError("EXTRACTION_TIMEOUT")
        try:
            async with asyncio.timeout(timeout):
                request = _structured_text(document)
                if repair_data is not None:
                    request = json.dumps(
                        {**json.loads(request), "item_to_repair": repair_data},
                        ensure_ascii=False,
                    )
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
                    if on_request is not None:
                        on_request()
                    response = await client.models.generate_content(
                        model=self._model,
                        contents=request,
                        config=types.GenerateContentConfig(
                            system_instruction=instruction,
                            response_mime_type="application/json",
                            response_json_schema=schema,
                            candidate_count=1,
                            thinking_config=(
                                types.ThinkingConfig(
                                    thinking_level=self._thinking_level.upper()
                                )
                                if self._thinking_level
                                else None
                            ),
                        ),
                    )
        except (TimeoutError, httpx2.TimeoutException) as exc:
            raise GeminiExtractionError(
                "EXTRACTION_TIMEOUT", exception_type=type(exc).__name__
            ) from None
        except errors.APIError as exc:
            raise GeminiExtractionError(
                _api_code(exc),
                _retry_after(exc),
                http_status=exc.code,
                exception_type=type(exc).__name__,
            ) from None
        except httpx2.TransportError as exc:
            raise GeminiExtractionError(
                "EXTRACTION_UNAVAILABLE", exception_type=type(exc).__name__
            ) from None
        except (DocumentNotApproved, UnsupportedDocument):
            raise
        except OSError:
            raise GeminiExtractionError("EXTRACTION_CONFIG") from None
        except ValueError:
            raise GeminiExtractionError("INVALID_EXTRACTION") from None

        return response
