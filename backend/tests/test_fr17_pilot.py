import asyncio
import hashlib
import json
from pathlib import Path

import httpx2
import pytest
from pydantic import SecretStr

from app.core.extraction_config import DocumentNotApproved, ExtractionConfig
from tests.test_gemini_extraction import response
from tests.test_real_ai import pdf


def test_guarded_pair(tmp_path, monkeypatch, capsys):
    monkeypatch.syspath_prepend(
        str(Path(__file__).parents[2] / "research/medical_record/scripts")
    )
    import fr17_pilot as pilot

    data = pdf(*[lambda c: c.drawString(40, 400, "Synthetic only")] * 5)
    path = tmp_path / "pilot.pdf"
    path.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "documents": [
                    {
                        "sha256": digest,
                        "synthetic_confirmed": True,
                        "cloud_approved": True,
                    }
                ],
            }
        )
    )
    config = ExtractionConfig(
        "gemini", SecretStr("fake-key"), "gemini-3.5-flash-lite", manifest, 45, 1, "low"
    )
    monkeypatch.setattr(pilot, "PDF", path)
    monkeypatch.setattr(pilot, "SHA", digest)
    monkeypatch.setattr(pilot, "load_extraction_config", lambda: config)
    requests = []
    client = pilot.genai.Client

    async def mock(request):
        requests.append(json.loads(request.content))
        groups = {
            k: {"status": "not_mentioned", "items": []}
            for k in (
                "symptoms",
                "medical_history",
                "allergies",
                "medications",
                "test_times",
            )
        }
        return httpx2.Response(200, json=response(json.dumps({"groups": groups})))

    def stub(**kwargs):
        opts = kwargs["http_options"]
        assert opts.retry_options.attempts == 1
        opts.async_client_args["transport"] = httpx2.MockTransport(mock)
        return client(**kwargs)

    monkeypatch.setattr(pilot.genai, "Client", stub)
    assert asyncio.run(pilot.main(False)) == 0 and requests == []
    assert asyncio.run(pilot.main(True)) == 0
    assert len(requests) == 2
    assert requests[0]["contents"] == requests[1]["contents"]
    assert requests[0]["generationConfig"] != requests[1]["generationConfig"]
    assert requests[0]["systemInstruction"] != requests[1]["systemInstruction"]
    output = capsys.readouterr().out
    assert "fake-key" not in output and "Synthetic only" not in output
    assert asyncio.run(pilot.main(True, followup=True)) == 0
    assert len(requests) == 3
    assert requests[2]["generationConfig"] == requests[1]["generationConfig"]
    assert requests[2]["contents"] == requests[1]["contents"]
    assert requests[2]["systemInstruction"] != requests[1]["systemInstruction"]
    manifest.write_text('{"version":1,"documents":[]}')
    with pytest.raises(DocumentNotApproved):
        asyncio.run(pilot.attempt(config, data, "v5", {}, live=True))
    with pytest.raises(ValueError, match="Invalid pilot input"):
        asyncio.run(pilot.attempt(config, data + b"x", "v4", {}, live=True))
    assert len(requests) == 3
