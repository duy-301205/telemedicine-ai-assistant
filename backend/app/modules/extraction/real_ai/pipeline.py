"""Standalone MT1 orchestration shared by the research CLI and future services."""

import asyncio
import hashlib
import logging
import random
from dataclasses import asdict, dataclass
from time import monotonic
from uuid import uuid4

from pydantic import ValidationError

from app.core.extraction_config import ExtractionConfig
from app.modules.documents.validation import ValidatedPdf

from .document_schema import ParsedDocument
from .extraction_schema import Group, Groups, RawExtractionResult, parse_extraction_json
from .gemini_provider import (
    PROMPT_VERSION,
    Attempt,
    GeminiExtractionError,
    GeminiExtractionProvider,
)
from .grounding import Citation, GroundingError, ground_evidence, normalize
from .pdf_parser import UnsupportedDocument
from .validation import SemanticValidationError, validate_item

PIPELINE_VERSION = "mt1-v3"
SCHEMA_VERSION = "d2-v1"
PARSER_VERSION = "pdf-layout-v4"
_RETRYABLE = {
    "INVALID_EXTRACTION",
    "UNVERIFIED_SOURCE",
    "SEMANTIC_VALIDATION_FAILED",
    "EXTRACTION_UNAVAILABLE",
    "EXTRACTION_RATE_LIMIT",
}


class PipelineError(RuntimeError):
    def __init__(
        self,
        code: str,
        request_count: int,
        elapsed_ms: int,
        *,
        http_status: int | None = None,
        exception_type: str | None = None,
    ):
        super().__init__(code)
        self.partial: dict | None = None
        self.page_issues: list[dict] = []
        self.missing_pages = False
        self.code = code
        self.request_count = request_count
        self.elapsed_ms = elapsed_ms
        self.http_status = http_status
        self.exception_type = exception_type


@dataclass(frozen=True, slots=True)
class GroundedExtractionResult:
    source: str
    status: str
    groups: dict
    structured_output: dict
    metadata: dict


def _citation_json(citation: Citation, document_id: str) -> dict:
    return {"document_id": document_id, **asdict(citation)}


def item_key(item):
    value = normalize(item.value).casefold()
    return (
        value.removeprefix("không "),
        *(
            normalize(v).casefold() if v else None
            for v in (
                item.context.subject,
                item.context.time,
                item.context.dose,
            )
        ),
    )


def _ground_group(
    document: ParsedDocument,
    name: str,
    group: Group,
    document_id: str,
    diagnostics: list[dict] | None = None,
) -> dict:
    items = {}
    for index, item in enumerate(group.items):
        key = item_key(item)
        citations = ()
        try:
            citations = tuple(
                ground_evidence(document, evidence) for evidence in item.evidence
            )
            validate_item(name, item, citations, document)
            if key in items and items[key]["assertion"] != item.assertion:
                raise SemanticValidationError(
                    "DUPLICATE_ASSERTION_CONFLICT",
                    "Inconsistent assertions for the same item",
                )
            if key in items and {e["page"] for e in items[key]["evidence"]} != {
                c.page for c in citations
            }:
                raise SemanticValidationError(
                    "CONTEXT_NOT_SUPPORTED", "Duplicate on another page"
                )
        except (GroundingError, SemanticValidationError) as exc:
            logging.getLogger(__name__).warning(
                "mt1_rejected run_id=%s stage=%s group=%s item_index=%d rule_id=%s decision=reject",
                document_id,
                "semantic" if citations else "grounding",
                name,
                index,
                getattr(exc, "rule_id", "SOURCE_NOT_VERIFIED"),
            )
            if diagnostics is not None:
                diagnostics.append(
                    {
                        "stage": "validation",
                        "group": name,
                        "item_index": index,
                        "item": item.model_dump(),
                        "grounding": "passed" if citations else "rejected",
                        "semantic": "rejected" if citations else "not_checked",
                        "resolved_evidence": [
                            _citation_json(c, document_id) for c in citations
                        ],
                        "rule_id": getattr(exc, "rule_id", "SOURCE_NOT_VERIFIED"),
                        "reason": str(exc),
                    }
                )
            raise
        if key in items:
            for citation in citations:
                evidence = _citation_json(citation, document_id)
                if evidence not in items[key]["evidence"]:
                    items[key]["evidence"].append(evidence)
            items[key]["single_citation_eligible"] = len(items[key]["evidence"]) == 1
            continue
        evidence = [
            _citation_json(citation, document_id)
            for citation in dict.fromkeys(citations)
        ]
        items[key] = {
            "value": item.value,
            "assertion": item.assertion,
            "context": item.context.model_dump(),
            "verified": True,
            "source_matched": True,
            "semantic_validation": "passed",
            "single_citation_eligible": len(evidence) == 1,
            "evidence": evidence,
        }
    return {"status": group.status, "items": list(items.values())}


class ExtractionPipeline:
    def __init__(self, config: ExtractionConfig):
        self._provider = GeminiExtractionProvider(config)
        self._config = config

    async def run(
        self,
        content: bytes,
        *,
        validated: ValidatedPdf | None = None,
        diagnostics: list[dict] | None = None,
        replay: dict | None = None,
    ) -> GroundedExtractionResult:
        started = monotonic()
        deadline = started + self._config.timeout_seconds
        request_count = 0
        token_usage = []
        model_versions = []
        document_id = str(uuid4())
        accepted: dict[str, Group] = {}
        rejected: set[str] = set()
        wanted = tuple(Groups.model_fields)

        def elapsed_ms() -> int:
            return round((monotonic() - started) * 1000)

        def count_request() -> None:
            nonlocal request_count
            if monotonic() >= deadline:
                raise GeminiExtractionError("EXTRACTION_TIMEOUT")
            request_count += 1

        usage = None

        def record_failure(code: str, retry: bool = False) -> None:
            logging.getLogger(__name__).warning(
                "mt1_attempt run_id=%s code=%s requests=%d elapsed_ms=%d retry=%s tokens=%s",
                document_id,
                code,
                request_count,
                elapsed_ms(),
                retry,
                usage,
            )

        def capture(response: dict) -> None:
            nonlocal usage
            usage = {
                k: v
                for k, v in (response.get("tokens") or {}).items()
                if k in {"input", "output", "thinking", "total"} and type(v) is int
            }
            if response.get("schema") != "accepted":
                for name, index in response.get("invalid_items", []):
                    logging.getLogger(__name__).warning(
                        "mt1_rejected run_id=%s stage=schema group=%s item_index=%d rule_id=ITEM_SCHEMA_INVALID decision=reject",
                        document_id,
                        name,
                        index,
                    )
                logging.getLogger(__name__).warning(
                    "mt1_rejected run_id=%s stage=schema rule_id=%s decision=reject",
                    document_id,
                    "SCHEMA_INVALID"
                    if response.get("schema") == "rejected"
                    else "INCOMPLETE_RESPONSE",
                )
            if diagnostics is not None:
                diagnostics.append(
                    {
                        "stage": "response",
                        "run_id": document_id,
                        "attempt": request_count,
                        "elapsed_ms": elapsed_ms(),
                        **response,
                    }
                )

        try:
            async with asyncio.timeout(max(0, deadline - monotonic())):
                document = await self._provider.prepare_document(content, validated)
                retries = self._config.max_retries if replay is None else 0
                for attempt_index in range(1 + retries):
                    usage = None
                    repair = tuple(name for name in wanted if name not in accepted)
                    repairing = bool(rejected)
                    try:
                        if replay is None:
                            attempt = await self._provider._extract_prepared(
                                content,
                                document,
                                timeout_seconds=deadline - monotonic(),
                                repair_groups=repair if repairing else (),
                                on_request=count_request,
                                on_response=capture,
                            )
                        else:
                            try:
                                parsed = parse_extraction_json(replay["raw_text"])
                            except (ValueError, RecursionError, ValidationError):
                                capture(
                                    {
                                        "schema": "rejected",
                                        "raw_text": replay["raw_text"],
                                    }
                                )
                                raise GeminiExtractionError(
                                    "INVALID_EXTRACTION"
                                ) from None
                            attempt = Attempt(
                                parsed,
                                replay.get("model_version"),
                                replay.get("tokens"),
                            )
                        token_usage.append(attempt.tokens)
                        model_versions.append(attempt.model_version)
                        failure = None
                        for name in repair:
                            group = getattr(attempt.result.groups, name)
                            if name in rejected and group.status == "not_mentioned":
                                # A repair may not turn a rejected sourced claim into missing data.
                                logging.getLogger(__name__).warning(
                                    "mt1_rejected run_id=%s stage=repair group=%s rule_id=REPAIR_EMPTY decision=reject",
                                    document_id,
                                    name,
                                )
                                failure = "UNVERIFIED_SOURCE"
                                continue
                            try:
                                grounded = _ground_group(
                                    document, name, group, document_id, diagnostics
                                )
                            except GroundingError:
                                rejected.add(name)
                                failure = "UNVERIFIED_SOURCE"
                            except SemanticValidationError:
                                rejected.add(name)
                                failure = "SEMANTIC_VALIDATION_FAILED"
                            else:
                                accepted[name] = group
                                if diagnostics is not None:
                                    diagnostics.append(
                                        {
                                            "stage": "validation",
                                            "group": name,
                                            "grounding": "passed",
                                            "semantic": "passed",
                                            "grounded_group": grounded,
                                        }
                                    )
                        if failure:
                            raise GeminiExtractionError(failure)
                        groups = {
                            name: _ground_group(
                                document, name, accepted[name], document_id
                            )
                            for name in wanted
                        }
                        raw = RawExtractionResult(
                            groups=Groups(**accepted)
                        ).model_dump()
                        if monotonic() >= deadline:
                            raise GeminiExtractionError("EXTRACTION_TIMEOUT")
                        return GroundedExtractionResult(
                            "gemini",
                            "succeeded",
                            groups,
                            raw,
                            {
                                "document_id": document_id,
                                "document_sha256": hashlib.sha256(content).hexdigest(),
                                "model": self._config.model,
                                "thinking_level": self._config.thinking_level,
                                "model_version": model_versions[-1],
                                "attempt_model_versions": model_versions,
                                "prompt_version": PROMPT_VERSION,
                                "pipeline_version": PIPELINE_VERSION,
                                "parser_version": PARSER_VERSION,
                                "schema_version": SCHEMA_VERSION,
                                "elapsed_ms": elapsed_ms(),
                                "request_count": request_count,
                                "token_usage_by_response": token_usage,
                                "run_mode": "live" if replay is None else "replay",
                            },
                        )
                    except GeminiExtractionError as exc:
                        if (
                            attempt_index >= retries
                            or exc.code not in _RETRYABLE
                            or deadline - monotonic() < 1.0
                        ):
                            raise
                        if exc.code in {
                            "EXTRACTION_UNAVAILABLE",
                            "EXTRACTION_RATE_LIMIT",
                        }:
                            delay = max(exc.retry_after, random.uniform(0.15, 0.30))
                            if deadline - monotonic() < delay + 1.0:
                                raise
                            await asyncio.sleep(delay)
                            if deadline - monotonic() < 1.0:
                                raise
                        record_failure(exc.code, retry=True)
        except UnsupportedDocument:
            record_failure("UNSUPPORTED_DOCUMENT")
            raise
        except TimeoutError:
            record_failure("EXTRACTION_TIMEOUT")
            raise PipelineError(
                "EXTRACTION_TIMEOUT",
                request_count,
                elapsed_ms(),
                exception_type="TimeoutError",
            ) from None
        except GeminiExtractionError as exc:
            record_failure(exc.code)
            error = PipelineError(
                exc.code,
                request_count,
                elapsed_ms(),
                http_status=exc.http_status,
                exception_type=exc.exception_type,
            )
            if (
                exc.code in {"SEMANTIC_VALIDATION_FAILED", "UNVERIFIED_SOURCE"}
                and rejected
                and any(g.items for g in accepted.values())
            ):
                error.partial = {
                    name: _ground_group(document, name, accepted[name], document_id)
                    if name in accepted
                    else {"status": "unverified", "items": []}
                    for name in wanted
                }
            raise error from None
        raise AssertionError("Invalid retry configuration")
