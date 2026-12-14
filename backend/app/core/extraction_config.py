import hashlib
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError


class ExtractionConfigurationError(ValueError):
    pass


class DocumentNotApproved(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ExtractionConfig:
    provider: Literal["mock", "gemini"] = "mock"
    api_key: SecretStr | None = None
    model: str | None = None
    manifest: Path | None = None
    timeout_seconds: int = 30
    max_retries: int = 1
    thinking_level: Literal["minimal", "low", "medium", "high"] | None = None


def load_extraction_config(env: Mapping[str, str] | None = None) -> ExtractionConfig:
    env = os.environ if env is None else env
    provider = env.get("MEDICAL_RECORD_AI_PROVIDER", "mock")
    if provider == "mock":
        return ExtractionConfig()
    if provider != "gemini":
        raise ExtractionConfigurationError("Invalid extraction provider")
    key = env.get("GEMINI_API_KEY", "").strip()
    model = env.get("GEMINI_MODEL", "").strip()
    manifest = Path(env.get("MEDICAL_RECORD_AI_SYNTHETIC_MANIFEST", ""))
    seconds = env.get("MEDICAL_RECORD_AI_TIMEOUT_SECONDS", "30")
    retries = env.get("MEDICAL_RECORD_AI_MAX_RETRIES", "1")
    thinking_level = env.get("GEMINI_THINKING_LEVEL", "").strip()
    if not key or re.fullmatch(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*", model) is None:
        raise ExtractionConfigurationError("Gemini key and model are required")
    if not manifest.is_absolute():
        raise ExtractionConfigurationError(
            "An absolute synthetic manifest path is required"
        )
    if (
        re.fullmatch(r"[0-9]{1,6}", seconds) is None
        or int(seconds) < 1
        or retries not in {"0", "1"}
        or thinking_level not in {"", "minimal", "low", "medium", "high"}
    ):
        raise ExtractionConfigurationError(
            "Invalid Gemini timeout or retry configuration"
        )
    return ExtractionConfig(
        "gemini",
        SecretStr(key),
        model,
        manifest,
        int(seconds),
        int(retries),
        thinking_level or None,
    )


def reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


class _Approval(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    synthetic_confirmed: bool
    cloud_approved: bool


class _Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version: int = Field(ge=1, le=1)
    documents: list[_Approval]


def require_synthetic_approval(content: bytes, path: Path) -> None:
    """Re-read the operator manifest before each request, including retries."""
    try:
        with path.open("rb") as file:
            raw = file.read(1_048_577)
        if len(raw) > 1_048_576:
            raise ValueError("Manifest too large")
        manifest = _Manifest.model_validate(
            json.loads(raw, object_pairs_hook=reject_duplicate_keys)
        )
    except (OSError, ValueError, RecursionError, ValidationError):
        raise DocumentNotApproved(
            "Synthetic approval manifest unavailable or invalid"
        ) from None
    approvals = {item.sha256: item for item in manifest.documents}
    if len(approvals) != len(manifest.documents):
        raise DocumentNotApproved("Duplicate synthetic document approvals")
    approval = approvals.get(hashlib.sha256(content).hexdigest())
    if approval is None or not (
        approval.synthetic_confirmed and approval.cloud_approved
    ):
        raise DocumentNotApproved("Document lacks synthetic cloud approval")
