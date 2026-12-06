import hashlib
import json
import math
import re
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any, Literal, Protocol
from uuid import UUID

from PIL import Image, ImageFile, UnidentifiedImageError
from pydantic import ValidationError

from app.modules.xray.config import MAX_IMAGE_EDGE, MAX_IMAGE_PIXELS, MAX_STORED_BYTES
from app.modules.xray.schemas import Prediction, Provider, Roi, Succeeded

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_DEFAULT_FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class XrayProviderUnavailableError(Exception):
    """Raised when the X-ray provider is temporarily unavailable."""


class InvalidXrayFixtureError(Exception):
    """Raised when the manifest, fixture, or provider output is invalid."""


class InvalidXrayInputError(Exception):
    """Raised when the normalized X-ray input fails integrity checks."""


@dataclass(frozen=True, slots=True)
class XrayAnalysisInput:
    image_id: UUID
    source_sha256: str
    stored_sha256: str
    width: int
    height: int
    content: bytes


@dataclass(frozen=True, slots=True)
class XrayProviderResult:
    provider: Provider
    outcome: Literal["succeeded", "no_fixture"]
    predictions: list[Prediction] | None = None


class XrayAnalysisProvider(Protocol):
    """Boundary for mock and future real X-ray analysis providers."""

    @property
    def identity(self) -> Provider: ...

    def analyze(self, image: XrayAnalysisInput) -> XrayProviderResult: ...


def validate_provider_input(image: XrayAnalysisInput) -> None:
    """Verify normalized PNG bytes, dimensions, and integrity hashes."""
    if not _SHA256_RE.fullmatch(image.source_sha256) or not _SHA256_RE.fullmatch(
        image.stored_sha256
    ):
        raise InvalidXrayInputError("Invalid SHA-256 digest format.")
    if not 1 <= len(image.content) <= MAX_STORED_BYTES:
        raise InvalidXrayInputError("Stored image byte size out of bounds.")
    if not image.content.startswith(_PNG_SIGNATURE):
        raise InvalidXrayInputError("Stored representation must be PNG.")
    if hashlib.sha256(image.content).hexdigest() != image.stored_sha256:
        raise InvalidXrayInputError("Stored image integrity digest mismatch.")
    if (
        not 1 <= image.width <= MAX_IMAGE_EDGE
        or not 1 <= image.height <= MAX_IMAGE_EDGE
        or image.width * image.height > MAX_IMAGE_PIXELS
    ):
        raise InvalidXrayInputError("Image dimensions out of bounds.")

    previous_truncated = ImageFile.LOAD_TRUNCATED_IMAGES
    ImageFile.LOAD_TRUNCATED_IMAGES = False
    try:
        with Image.open(BytesIO(image.content), formats=["PNG"]) as opened:
            opened.verify()
        with Image.open(BytesIO(image.content), formats=["PNG"]) as decoded:
            decoded.load()
            if decoded.size != (image.width, image.height):
                raise InvalidXrayInputError("Image dimensions do not match metadata.")
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
    ) as exc:
        raise InvalidXrayInputError("Stored PNG image could not be decoded.") from exc
    finally:
        ImageFile.LOAD_TRUNCATED_IMAGES = previous_truncated


def _reject_non_finite(constant: str) -> Any:
    raise InvalidXrayFixtureError(f"Non-finite JSON constant: {constant}")


def _parse_json_strict(raw_text: str) -> Any:
    try:
        return json.loads(raw_text, parse_constant=_reject_non_finite)
    except json.JSONDecodeError as exc:
        raise InvalidXrayFixtureError("Invalid JSON payload.") from exc


def _parse_predictions(raw_predictions: Any) -> list[Prediction]:
    if not isinstance(raw_predictions, list):
        raise InvalidXrayFixtureError("Predictions must be a list.")
    parsed: list[Prediction] = []
    for item in raw_predictions:
        if not isinstance(item, dict):
            raise InvalidXrayFixtureError("Each prediction must be an object.")
        raw_score = item.get("score")
        if (
            isinstance(raw_score, bool)
            or not isinstance(raw_score, (int, float))
            or not math.isfinite(float(raw_score))
        ):
            raise InvalidXrayFixtureError("Prediction score must be a finite number.")
        raw_rois = item.get("rois")
        if not isinstance(raw_rois, list):
            raise InvalidXrayFixtureError("Prediction ROIs must be a list.")
        rois: list[Roi] = []
        for raw_roi in raw_rois:
            if not isinstance(raw_roi, dict):
                raise InvalidXrayFixtureError("Each ROI must be an object.")
            for coord in ("x", "y", "width", "height"):
                val = raw_roi.get(coord)
                if (
                    isinstance(val, bool)
                    or not isinstance(val, (int, float))
                    or not math.isfinite(float(val))
                ):
                    raise InvalidXrayFixtureError("ROI coordinate must be finite.")
            try:
                rois.append(Roi.model_validate(raw_roi))
            except ValidationError as exc:
                raise InvalidXrayFixtureError("Invalid ROI schema.") from exc
        try:
            parsed.append(
                Prediction.model_validate(
                    {
                        "label": item.get("label"),
                        "score": float(raw_score),
                        "rois": rois,
                    }
                )
            )
        except ValidationError as exc:
            raise InvalidXrayFixtureError("Invalid prediction schema.") from exc
    return parsed


def validate_provider_result(
    result: XrayProviderResult, image: XrayAnalysisInput
) -> XrayProviderResult:
    """Validate provider output against the X-ray contract before persistence."""
    if result.outcome == "no_fixture":
        if result.predictions is not None:
            raise InvalidXrayFixtureError(
                "no_fixture result must not contain predictions."
            )
        return result
    if result.outcome != "succeeded":
        raise InvalidXrayFixtureError("Unsupported provider outcome.")
    if result.predictions is None:
        raise InvalidXrayFixtureError("succeeded result must contain predictions.")
    try:
        Succeeded(
            imageId=image.image_id,
            status="succeeded",
            provider=result.provider,
            processedAt="2026-01-01T00:00:00Z",
            predictions=result.predictions,
        )
    except ValidationError as exc:
        raise InvalidXrayFixtureError(
            "Provider result violates contract schema."
        ) from exc
    return result


class MockXrayProvider:
    """Synthetic X-ray provider keyed strictly by source byte SHA-256."""

    def __init__(
        self,
        fixtures_dir: Path | None = None,
        *,
        provider_id: str = "mock-xray",
        provider_version: str = "1.0.0",
    ) -> None:
        self._fixtures_dir = fixtures_dir or _DEFAULT_FIXTURES_DIR
        self._identity = Provider(kind="mock", id=provider_id, version=provider_version)

    @property
    def identity(self) -> Provider:
        return self._identity

    def analyze(self, image: XrayAnalysisInput) -> XrayProviderResult:
        validate_provider_input(image)

        manifest_path = self._fixtures_dir / "manifest.json"
        try:
            manifest_raw = manifest_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise InvalidXrayFixtureError("Fixture manifest cannot be read.") from exc
        manifest = _parse_json_strict(manifest_raw)
        if not isinstance(manifest, dict):
            raise InvalidXrayFixtureError("Fixture manifest must be an object.")

        fixtures = manifest.get("fixtures")
        if not isinstance(fixtures, dict):
            raise InvalidXrayFixtureError("Manifest fixtures must be an object.")

        fixture_rel = fixtures.get(image.source_sha256)
        if fixture_rel is None:
            return XrayProviderResult(
                provider=self._identity, outcome="no_fixture", predictions=None
            )
        if not isinstance(fixture_rel, str):
            raise InvalidXrayFixtureError("Invalid fixture mapping.")

        base_dir = self._fixtures_dir.resolve()
        fixture_path = (self._fixtures_dir / fixture_rel).resolve()
        if not fixture_path.is_relative_to(base_dir):
            raise InvalidXrayFixtureError("Invalid fixture path.")

        try:
            payload_raw = fixture_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise InvalidXrayFixtureError("Fixture file cannot be read.") from exc
        payload = _parse_json_strict(payload_raw)
        if not isinstance(payload, dict):
            raise InvalidXrayFixtureError("Fixture payload must be an object.")

        if payload.get("source_sha256") != image.source_sha256:
            raise InvalidXrayFixtureError("Fixture source digest mismatch.")
        if (
            payload.get("normalized_width") != image.width
            or payload.get("normalized_height") != image.height
        ):
            raise InvalidXrayFixtureError("Fixture dimensions mismatch.")

        predictions = _parse_predictions(payload.get("predictions"))
        return validate_provider_result(
            XrayProviderResult(
                provider=self._identity,
                outcome="succeeded",
                predictions=predictions,
            ),
            image,
        )
