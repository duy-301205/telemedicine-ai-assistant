"""Standalone MT1 orchestration shared by the research CLI and future services."""

import asyncio
import hashlib
import random
from dataclasses import asdict, dataclass
from time import monotonic
from uuid import uuid4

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
from .validation import SemanticValidationError, validate_item

PIPELINE_VERSION = "mt1-v3"
SCHEMA_VERSION = "d2-v1"
PARSER_VERSION = "pdf-layout-v3"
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
        except (GroundingError, SemanticValidationError) as exc:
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
            if {e["page"] for e in items[key]["evidence"]} != {
                c.page for c in citations
            }:
                raise SemanticValidationError(
                    "CONTEXT_NOT_SUPPORTED", "Duplicate on another page"
                )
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

        def capture(response: dict) -> None:
            if diagnostics is not None:
                diagnostics.append({"stage": "response", **response})

        try:
            async with asyncio.timeout(max(0, deadline - monotonic())):
                document = await asyncio.to_thread(
                    self._provider._prepare, content, validated
                )
                retries = self._config.max_retries if replay is None else 0
                for attempt_index in range(1 + retries):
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
                                on_response=capture
                                if diagnostics is not None
                                else None,
                            )
                        else:
                            attempt = Attempt(
                                parse_extraction_json(replay["raw_text"]),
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
        except TimeoutError:
            raise PipelineError(
                "EXTRACTION_TIMEOUT",
                request_count,
                elapsed_ms(),
                exception_type="TimeoutError",
            ) from None
        except GeminiExtractionError as exc:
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
