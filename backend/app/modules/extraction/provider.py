import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol
from uuid import UUID


class ExtractionUnavailableError(Exception):
    """Raised when the extraction provider is temporarily unavailable."""


class InvalidExtractionError(Exception):
    """Raised when the extraction provider or fixture produces invalid data."""


@dataclass(frozen=True, slots=True)
class ExtractionDocument:
    document_id: UUID
    content_sha256: str
    page_count: int
    content: bytes


@dataclass(frozen=True, slots=True)
class ExtractionResult:
    source: Literal["mock"]
    outcome: Literal["succeeded", "no_fixture"]
    groups: dict[str, list[dict[str, Any]]] | None = None


class ExtractionProvider(Protocol):
    """Interface for extracting structured medical record data from a verified PDF."""

    def extract(self, document: ExtractionDocument) -> ExtractionResult: ...


_DEFAULT_FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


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
