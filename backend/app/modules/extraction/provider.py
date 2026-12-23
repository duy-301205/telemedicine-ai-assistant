import asyncio
import hashlib
import json
import logging
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol
from uuid import UUID

from app.core.extraction_config import (
    DocumentNotApproved,
    ExtractionConfig,
    ExtractionConfigurationError,
    require_synthetic_approval,
)
from app.modules.documents.validation import ValidatedPdf
from app.modules.extraction.real_ai.gemini_provider import PROMPT_VERSION
from app.modules.extraction.real_ai.pdf_parser import UnsupportedDocument
from app.modules.extraction.real_ai.pipeline import (
    PARSER_VERSION,
    PIPELINE_VERSION,
    SCHEMA_VERSION,
    ExtractionPipeline,
    PipelineError,
)


class ExtractionUnavailableError(Exception):
    """Raised when the extraction provider is temporarily unavailable."""


class InvalidExtractionError(Exception):
    """Raised when the extraction provider or fixture produces invalid data."""

    partial: dict | None = None
    verified_regions: frozenset[str] | None = None


class ExtractionTimeoutError(ExtractionUnavailableError):
    """Raised when real extraction exceeds its monotonic deadline."""


class ExtractionConfigError(Exception):
    """Raised when extraction configuration is missing or invalid."""


class ExtractionQuotaError(Exception):
    """Raised when upstream provider quota is exhausted."""


class ExtractionNotAllowedError(Exception):
    """Raised when a PDF is outside the approved synthetic manifest."""


class UnsupportedDocumentError(Exception):
    """Raised when the document fails parser structural or safety gates."""


class UnverifiedSourceError(InvalidExtractionError):
    """Raised when grounded evidence cannot form a single valid citation."""


@dataclass(frozen=True, slots=True)
class ExtractionDocument:
    document_id: UUID
    content_sha256: str
    page_count: int
    content: bytes


@dataclass(frozen=True, slots=True)
class ExtractionResult:
    source: Literal["mock", "gemini"]
    outcome: Literal["succeeded", "no_fixture"]
    groups: dict[str, list[dict[str, Any]]] | None = None
    pipeline_key: str | None = None
    metadata: dict[str, Any] | None = None
    verified_regions: frozenset[str] | None = None


class ExtractionProvider(Protocol):
    """Interface for extracting structured medical record data from a verified PDF."""

    def extract(self, document: ExtractionDocument) -> ExtractionResult: ...


_DEFAULT_FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
_PROMPTS_DIR = Path(__file__).resolve().parent / "real_ai" / "prompts"


def _prompt_digest() -> str:
    prompt_path = _PROMPTS_DIR / f"{PROMPT_VERSION}.txt"
    return hashlib.sha256(prompt_path.read_text(encoding="utf-8").encode()).hexdigest()


def compute_pipeline_key(config: ExtractionConfig, *, fr17: bool = False) -> str:
    """Deterministic SHA-256 of normalized real-extraction configuration without secrets."""
    if fr17:
        from .real_ai.fr17 import versions

        variant = versions()
    else:
        variant = {
            "prompt_version": PROMPT_VERSION,
            "prompt_digest": _prompt_digest(),
            "parser_version": PARSER_VERSION,
            "pipeline_version": PIPELINE_VERSION,
            "schema_version": SCHEMA_VERSION,
        }
    canonical = json.dumps(
        {
            "provider": config.provider,
            "model": config.model,
            "thinking_level": config.thinking_level,
            "ocr": os.environ.get("MT1_OCR") == "tesseract-vie",
            "timeout_seconds": config.timeout_seconds,
            "max_retries": config.max_retries,
            **variant,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _format_display_value(item: dict[str, Any], group: str = "symptoms") -> str:
    value = str(item["value"]).strip()
    assertion = item.get("assertion", "present")
    context = item.get("context") or {}
    # D2 projects assertion into the public value. Do this before adding context.
    normalized = " ".join(unicodedata.normalize("NFC", value).casefold().split())
    if assertion == "negated" and not re.search(
        r"\b(?:không|chưa|phủ nhận|phủ định)\b", normalized
    ):
        value = ("Không " if group == "symptoms" else "Phủ định: ") + value
    parts: list[str] = []
    for key in (
        "subject",
        "formulation",
        "dose",
        "frequency",
        "route",
        "reaction",
        "test_name",
        "time",
    ):
        raw = context.get(key) or item.get(key)
        if isinstance(raw, str) and raw.strip():
            text = raw.strip()
            term = " ".join(unicodedata.normalize("NFC", text).casefold().split())
            if not re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", normalized):
                parts.append(text)
    if item.get("status"):
        parts.append(
            {
                "ordered": "Đã có y lệnh",
                "home_current": "Đang dùng",
                "administered": "Đã thực hiện",
                "stopped": "Đã ngừng",
                "planned": "Dự kiến",
                "unknown": "Chưa rõ trạng thái",
            }[item["status"]]
        )
    if item.get("event"):
        parts.append(
            {
                "order": "Chỉ định",
                "collection": "Lấy mẫu",
                "result": "Trả kết quả",
                "unknown": "Chưa rõ loại mốc",
            }[item["event"]]
        )
    if parts:
        value = f"{value} ({', '.join(parts)})"
    if assertion == "uncertain" and not value.casefold().startswith("chưa chắc chắn"):
        value = f"Chưa chắc chắn: {value}"
    elif assertion == "conflicting" and not value.casefold().startswith("mâu thuẫn"):
        value = f"Mâu thuẫn: {value}"
    return value


def _evidence_rect(ev: dict[str, Any]) -> dict[str, float]:
    direct = ev.get("rect")
    if isinstance(direct, dict):
        return {
            "left": float(direct["left"]),
            "top": float(direct["top"]),
            "right": float(direct["right"]),
            "bottom": float(direct["bottom"]),
        }
    spans = ev.get("spans")
    if isinstance(spans, (list, tuple)) and spans:
        rects = [
            s["rect"]
            for s in spans
            if isinstance(s, dict) and isinstance(s.get("rect"), dict)
        ]
        if rects:
            return {
                "left": min(float(r["left"]) for r in rects),
                "top": min(float(r["top"]) for r in rects),
                "right": max(float(r["right"]) for r in rects),
                "bottom": max(float(r["bottom"]) for r in rects),
            }
    raise UnverifiedSourceError("Evidence entry is missing valid rect or spans")


def _citation(ev: dict[str, Any], document_id: UUID) -> dict[str, Any]:
    """One grounded quote maps to exactly one source region."""
    return {
        "document_id": str(document_id),
        "page": ev["page"],
        "rect": _evidence_rect(ev),
        "source_text": ev["source_text"],
        **({"source_type": "ocr"} if ev.get("source_type") == "ocr" else {}),
    }


def adapt_grounded_groups(
    grounded_groups: dict[str, Any], document_id: UUID
) -> dict[str, list[dict[str, Any]]]:
    """Adapt D2 internal grounded groups into public items, preserving each independently verified region."""
    adapted: dict[str, list[dict[str, Any]]] = {}
    for key, group in grounded_groups.items():
        items = group.get("items", []) if isinstance(group, dict) else []
        adapted_items: list[dict[str, Any]] = []
        for item in items:
            evidence = item.get("evidence", [])
            if not evidence:
                raise UnverifiedSourceError("Evidence list is empty")
            if len(evidence) > 1 and not (
                item.get("verified") is True
                and item.get("semantic_validation") == "passed"
            ):
                raise UnverifiedSourceError("Unverified multi-region evidence")
            first, *extra = [_citation(ev, document_id) for ev in evidence]
            adapted_items.append(
                {
                    "value": _format_display_value(item, key),
                    "citation": first,
                    **({"additional_citations": extra} if extra else {}),
                    **({"metadata": item["metadata"]} if "metadata" in item else {}),
                }
            )
        adapted[key] = adapted_items
    return adapted


class MockExtractionProvider:
    """Local synthetic fixture provider keyed strictly by PDF content SHA-256."""

    def __init__(self, fixtures_dir: Path | None = None) -> None:
        self._fixtures_dir = fixtures_dir or _DEFAULT_FIXTURES_DIR

    def extract(self, document: ExtractionDocument) -> ExtractionResult:
        manifest_path = self._fixtures_dir / "manifest.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise InvalidExtractionError("Manifest cannot be read") from exc

        fixtures = manifest.get("fixtures")
        if not isinstance(fixtures, dict):
            raise InvalidExtractionError("Manifest fixtures must be an object")

        fixture_rel = fixtures.get(document.content_sha256)
        if fixture_rel is None:
            return ExtractionResult(source="mock", outcome="no_fixture", groups=None)
        if not isinstance(fixture_rel, str):
            raise InvalidExtractionError("Invalid fixture mapping")

        fixture_path = (self._fixtures_dir / fixture_rel).resolve()
        if not fixture_path.is_relative_to(self._fixtures_dir.resolve()):
            raise InvalidExtractionError("Invalid fixture path")

        try:
            payload = json.loads(fixture_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise InvalidExtractionError("Fixture cannot be read") from exc

        if not isinstance(payload, dict):
            raise InvalidExtractionError("Fixture payload must be an object")
        if payload.get("content_sha256") != document.content_sha256:
            raise InvalidExtractionError("Fixture digest mismatch")
        groups = payload.get("groups")
        if not isinstance(groups, dict):
            raise InvalidExtractionError("Fixture groups must be an object")
        return ExtractionResult(source="mock", outcome="succeeded", groups=groups)


class GeminiRealExtractionProvider:
    """Adapter executing the shared MT1 ExtractionPipeline for Web integration."""

    def __init__(
        self,
        config: ExtractionConfig,
        *,
        pipeline: ExtractionPipeline | None = None,
    ) -> None:
        if config.provider != "gemini" or config.manifest is None:
            raise ExtractionConfigError("Gemini provider configuration is incomplete")
        self._config = config
        fr17 = pipeline is None and os.environ.get("MT1_FR17") == "1"
        if fr17:
            from .real_ai.fr17 import PagePipeline

            self._pipeline = PagePipeline(config)
        else:
            self._pipeline = pipeline or ExtractionPipeline(config)
        self.prompt_version = "extraction_v5_1" if fr17 else PROMPT_VERSION
        self.pipeline_key = compute_pipeline_key(config, fr17=fr17)

    def _regions(self, groups, document):
        """Freeze only grounded FR17 spans before public adaptation. Never serialize this set."""
        if self.prompt_version != "extraction_v5_1":
            return None
        return frozenset(
            json.dumps(
                [
                    document.content_sha256,
                    document.page_count,
                    _citation(ev, document.document_id),
                ],
                sort_keys=True,
            )
            for group in groups.values()
            for item in group["items"]
            if item.get("verified")
            for ev in item["evidence"]
        )

    def validate_synthetic_allowlist(self, content: bytes) -> None:
        assert self._config.manifest is not None
        try:
            require_synthetic_approval(content, self._config.manifest)
        except DocumentNotApproved as exc:
            raise ExtractionNotAllowedError(str(exc)) from None

    def extract(self, document: ExtractionDocument) -> ExtractionResult:
        self.validate_synthetic_allowlist(document.content)
        validated = ValidatedPdf(
            size_bytes=len(document.content),
            page_count=document.page_count,
            content_sha256=document.content_sha256,
        )
        try:
            grounded = asyncio.run(
                self._pipeline.run(document.content, validated=validated)
            )
        except UnsupportedDocument:
            raise UnsupportedDocumentError("UNSUPPORTED_DOCUMENT") from None
        except DocumentNotApproved as exc:
            raise ExtractionNotAllowedError(str(exc)) from None
        except PipelineError as exc:
            if exc.code == "UNSUPPORTED_DOCUMENT":
                raise UnsupportedDocumentError(exc.code) from None
            if exc.code == "EXTRACTION_TIMEOUT":
                raise ExtractionTimeoutError(exc.code) from None
            if exc.code == "EXTRACTION_CONFIG":
                raise ExtractionConfigError(exc.code) from None
            if exc.code == "EXTRACTION_QUOTA":
                raise ExtractionQuotaError(exc.code) from None
            if exc.code in {"EXTRACTION_UNAVAILABLE", "EXTRACTION_RATE_LIMIT"}:
                # Keep upstream diagnostics server-side without the SDK payload.
                logging.getLogger(__name__).warning(
                    "gemini_extraction_failed code=%s upstream_http=%s "
                    "exception_type=%s requests=%d elapsed_ms=%d",
                    exc.code,
                    exc.http_status,
                    exc.exception_type,
                    exc.request_count,
                    exc.elapsed_ms,
                )
                raise ExtractionUnavailableError(exc.code) from None
            error = (
                UnverifiedSourceError(exc.code)
                if exc.code == "UNVERIFIED_SOURCE"
                else InvalidExtractionError(exc.code)
            )
            if exc.partial:
                error.verified_regions = self._regions(exc.partial, document)
                error.partial = {
                    "groups": adapt_grounded_groups(exc.partial, document.document_id),
                    "group_status": {k: g["status"] for k, g in exc.partial.items()},
                    **({"page_issues": exc.page_issues} if exc.page_issues else {}),
                    **({"missing_pages": True} if exc.missing_pages else {}),
                }
            raise error from None

        public_groups = adapt_grounded_groups(grounded.groups, document.document_id)
        meta = grounded.metadata
        persisted_meta = {
            "model": meta.get("model"),
            "model_version": meta.get("model_version"),
            "prompt_version": meta.get("prompt_version"),
            "parser_version": meta.get("parser_version"),
            "pipeline_version": meta.get("pipeline_version"),
            "schema_version": meta.get("schema_version"),
            "elapsed_ms": meta.get("elapsed_ms"),
            "request_count": meta.get("request_count"),
            "token_usage_by_response": meta.get("token_usage_by_response"),
        }
        return ExtractionResult(
            source="gemini",
            outcome="succeeded",
            groups=public_groups,
            pipeline_key=self.pipeline_key,
            metadata=persisted_meta,
            verified_regions=self._regions(grounded.groups, document),
        )


def get_extraction_provider(
    config: ExtractionConfig | None = None,
) -> tuple[ExtractionConfig, ExtractionProvider]:
    """Resolve active extraction config and provider without silent fallback."""
    from app.core.extraction_config import load_extraction_config

    try:
        resolved = config or load_extraction_config()
    except ExtractionConfigurationError as exc:
        raise ExtractionConfigError(str(exc)) from None

    if resolved.provider == "mock":
        return resolved, MockExtractionProvider()
    return resolved, GeminiRealExtractionProvider(resolved)
