"""Run the bounded T009 model comparison. Prompts are synthetic and contain no PDF."""

import argparse
import asyncio
import json
import os
from pathlib import Path
from time import monotonic

from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ConfigDict, ValidationError

from app.core.extraction_config import reject_duplicate_keys

MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash",
    "gemini-3.8-flash",
)
BASIC_PROMPT = "Reply with exactly: OK"
SOURCE = "Bệnh nhân ho khan trong 3 ngày, không sốt. Có tiền sử tăng huyết áp 5 năm."
STRUCTURED_PROMPT = (
    "Trích xuất nguyên văn triệu chứng hiện có, triệu chứng phủ định và tiền sử bệnh "
    "vào đúng các trường của schema. Mỗi nhóm có đúng một mục với value và quote; "
    "quote phải là đoạn nguồn nguyên văn, gồm phủ định hoặc thời gian nếu có. "
    "Với triệu chứng phủ định, value có thể ghi 'sốt' hoặc 'không sốt'.\n" + SOURCE
)
EXPECTED = {
    "current_symptoms": ("ho khan", "ho khan trong 3 ngày"),
    "negated_symptoms": ("sốt", "không sốt"),
    "medical_history": ("tăng huyết áp", "tăng huyết áp 5 năm"),
}


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    value: str
    quote: str


class StructuredSample(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    current_symptoms: list[Claim]
    negated_symptoms: list[Claim]
    medical_history: list[Claim]


def structured_pass(text: str) -> bool:
    try:
        result = StructuredSample.model_validate(
            json.loads(text, object_pairs_hook=reject_duplicate_keys)
        )
    except (ValueError, ValidationError):
        return False
    for name, (value, phrase) in EXPECTED.items():
        claims = getattr(result, name)
        if len(claims) != 1:
            return False
        claim = claims[0]
        allowed = {value, phrase}
        if (
            claim.value.strip().casefold() not in allowed
            or claim.quote not in SOURCE
            or phrase not in claim.quote.casefold()
        ):
            return False
    return True


async def measure(key: str, model: str, phase: str) -> dict:
    result = dict(
        phase=phase,
        model_id=model,
        status="ERROR",
        http_status=None,
        latency_ms=None,
        thinking="model_default",
        token_usage=None,
        response=None,
        exception_type=None,
        request_count=0,
    )

    async def record_request(_request):
        if result["request_count"]:
            raise RuntimeError("Second outbound request blocked")
        result["request_count"] += 1

    async def record_response(response):
        result["http_status"] = response.status_code

    start = monotonic()
    try:
        async with asyncio.timeout(30):
            async with genai.Client(
                api_key=key,
                vertexai=False,
                http_options=types.HttpOptions(
                    base_url="https://generativelanguage.googleapis.com",
                    api_version="v1beta",
                    timeout=30_000,
                    retry_options=types.HttpRetryOptions(attempts=1),
                    async_client_args={
                        "trust_env": False,
                        "event_hooks": {
                            "request": [record_request],
                            "response": [record_response],
                        },
                    },
                ),
            ).aio as client:
                config = None
                if phase == "structured":
                    config = types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_json_schema=StructuredSample.model_json_schema(),
                    )
                response = await client.models.generate_content(
                    model=model,
                    contents=STRUCTURED_PROMPT if config else BASIC_PROMPT,
                    config=config,
                )
        value = response.text or ""
        result["response"] = value.replace(key, "<redacted>")[:8192]
        result["model_version"] = response.model_version
        if response.usage_metadata is not None:
            result["token_usage"] = response.usage_metadata.model_dump(
                exclude_none=True
            )
        passed = value == "OK" if phase == "basic" else structured_pass(value)
        result["status"] = "PASS" if passed else "UNEXPECTED_OUTPUT"
    except errors.APIError as exc:
        result["http_status"] = exc.code
        result["exception_type"] = type(exc).__name__
    except Exception as exc:
        result["exception_type"] = type(exc).__name__
    result["latency_ms"] = round((monotonic() - start) * 1000)
    return result


async def benchmark(key: str, output) -> None:
    basics = []
    for model in MODELS:
        row = await measure(key, model, "basic")
        output.write(json.dumps(row, ensure_ascii=False) + "\n")
        output.flush()
        print(f"{model} basic {row['status']} http={row['http_status']}", flush=True)
        if row["status"] == "PASS":
            basics.append(row)
        if row["http_status"] == 401:
            return
    for row in basics[:2]:
        model = row["model_id"]
        result = await measure(key, model, "structured")
        output.write(json.dumps(result, ensure_ascii=False) + "\n")
        output.flush()
        print(
            f"{model} structured {result['status']} http={result['http_status']}",
            flush=True,
        )
        if result["http_status"] == 401:
            return


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        parser.exit(2, "GEMINI_API_KEY is missing\n")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as output:
        asyncio.run(benchmark(key, output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
