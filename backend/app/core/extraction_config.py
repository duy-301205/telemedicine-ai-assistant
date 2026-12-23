import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from pydantic import SecretStr


class ExtractionConfigurationError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ExtractionConfig:
    provider: Literal["mock", "gemini"] = "mock"
    api_key: SecretStr | None = None
    model: str | None = None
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
    seconds = env.get("MEDICAL_RECORD_AI_TIMEOUT_SECONDS", "30")
    retries = env.get("MEDICAL_RECORD_AI_MAX_RETRIES", "1")
    thinking_level = env.get("GEMINI_THINKING_LEVEL", "").strip()
    if not key or re.fullmatch(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*", model) is None:
        raise ExtractionConfigurationError("Gemini key and model are required")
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
