import asyncio
import importlib.util
import io
import json
from pathlib import Path

import httpx2
import pytest


@pytest.fixture
def benchmark():
    path = (
        Path(__file__).parents[2]
        / "research/medical_record/scripts/benchmark_gemini.py"
    )
    spec = importlib.util.spec_from_file_location("gemini_benchmark_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_benchmark_wire_requests_and_budget(benchmark, monkeypatch):
    calls = []
    original = benchmark.genai.Client

    async def transport(request):
        body = json.loads(request.content)
        calls.append(body)
        if "generationConfig" in body:
            assert "responseJsonSchema" in body["generationConfig"]
            assert "thinkingConfig" not in body["generationConfig"]
            assert benchmark.SOURCE in body["contents"][0]["parts"][0]["text"]
            text = json.dumps(
                {
                    name: [{"value": value, "quote": phrase}]
                    for name, (value, phrase) in benchmark.EXPECTED.items()
                }
            )
        else:
            assert body["contents"][0]["parts"][0]["text"] == benchmark.BASIC_PROMPT
            text = "OK"
        return httpx2.Response(
            200,
            json={
                "candidates": [
                    {"finishReason": "STOP", "content": {"parts": [{"text": text}]}}
                ],
                "usageMetadata": {"totalTokenCount": 5},
            },
        )

    def client(**kwargs):
        options = kwargs["http_options"]
        assert options.retry_options.attempts == 1 and options.timeout == 30_000
        options.async_client_args["transport"] = httpx2.MockTransport(transport)
        return original(**kwargs)

    monkeypatch.setattr(benchmark.genai, "Client", client)
    log = io.StringIO()
    asyncio.run(benchmark.benchmark("fake-benchmark-key", log))
    rows = [json.loads(line) for line in log.getvalue().splitlines()]
    assert len(calls) == len(rows) == 6
    assert all(
        row["request_count"] == 1
        and row["http_status"] == 200
        and row["status"] == "PASS"
        for row in rows
    )
    assert [r["model_id"] for r in rows[4:]] == list(benchmark.MODELS[:2])


def test_benchmark_stops_on_authentication_error(benchmark, monkeypatch):
    async def measure(_key, model, phase):
        return {
            "model_id": model,
            "phase": phase,
            "status": "ERROR",
            "http_status": 401,
        }

    monkeypatch.setattr(benchmark, "measure", measure)
    log = io.StringIO()
    asyncio.run(benchmark.benchmark("fake", log))
    assert len(log.getvalue().splitlines()) == 1


@pytest.mark.parametrize("error", ["wrong_polarity", "wrong_quote", "missing"])
def test_benchmark_rejects_wrong_ground_truth(benchmark, error):
    result = {
        name: [{"value": value, "quote": phrase}]
        for name, (value, phrase) in benchmark.EXPECTED.items()
    }
    if error == "wrong_polarity":
        result["negated_symptoms"] = result["current_symptoms"]
    elif error == "wrong_quote":
        result["medical_history"][0]["quote"] = "bệnh lý khác"
    else:
        result.pop("medical_history")
    assert not benchmark.structured_pass(json.dumps(result))
