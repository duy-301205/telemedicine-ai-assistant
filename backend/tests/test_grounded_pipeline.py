import asyncio
import importlib.util
import json
from dataclasses import replace
from pathlib import Path

import pytest

from app.core.extraction_config import DocumentNotApproved, ExtractionConfig
from app.modules.extraction.real_ai import UnsupportedDocument, parse_pdf
from app.modules.extraction.real_ai.document_schema import ParsedDocument
from app.modules.extraction.real_ai.extraction_schema import Evidence
from app.modules.extraction.real_ai.grounding import GroundingError, ground_evidence
from app.modules.extraction.real_ai.pipeline import ExtractionPipeline, PipelineError
from tests.test_gemini_extraction import output, response, setup
from tests.test_real_ai import history, medicines, pdf, scan

__all__ = ["setup"]


def test_grounding_exact_normalized_and_second_page():
    doc = parse_pdf(pdf(history, medicines))
    ref = ground_evidence(doc, Evidence(block_id="P1-B002", quote="Ho khan, khó thở"))
    assert ref.source_text == "Ho khan,  khó thở"
    assert ref.page == 1
    assert (ref.start, ref.end) == (0, len(ref.source_text))
    assert ref.spans == doc.index["P1-B002"].spans
    second = ground_evidence(doc, Evidence(block_id="P2-B006", quote="Đang dùng"))
    assert second.page == 2
    assert 0 < second.spans[0].rect.left < second.spans[-1].rect.right <= 1


@pytest.mark.parametrize(
    ("block", "quote"), [("P9-B001", "Ho"), ("P1-B001", "Ho"), ("P1-B001", "sốt")]
)
def test_grounding_unknown_wrong_and_ambiguous(block, quote):
    doc = parse_pdf(pdf(lambda c: c.drawString(40, 420, "sốt và sốt")))
    with pytest.raises(GroundingError):
        ground_evidence(doc, Evidence(block_id=block, quote=quote))


def test_grounding_invalid_coordinates():
    doc = parse_pdf(pdf(history))
    p = doc.pages[0]
    b = p.blocks[0]
    span = replace(b.spans[0], rect=replace(b.spans[0].rect, right=1.1))
    malformed = ParsedDocument(
        (replace(p, blocks=(replace(b, spans=(span, *b.spans[1:])), *p.blocks[1:])),)
    )
    with pytest.raises(GroundingError, match="coordinates"):
        ground_evidence(malformed, Evidence(block_id=b.id, quote=b.text))


@pytest.fixture
def run_pipeline(setup):
    provider, content, manifest, approval, requests, state = setup
    config = ExtractionConfig("gemini", provider._key, provider._model, manifest)
    return ExtractionPipeline(config), content, approval, requests, state, config


def _set_output(state, value):
    state["body"] = response(json.dumps(value))
    state["body"].update(
        modelVersion="test-version", usageMetadata={"promptTokenCount": 12}
    )


def _item(value, block, quote, assertion="present", **context):
    return {
        "value": value,
        "assertion": assertion,
        "context": {"subject": None, "time": None, "dose": None} | context,
        "evidence": [{"block_id": block, "quote": quote}],
    }


def test_pipeline_success_metadata_and_multiple_sources(run_pipeline):
    pipeline, content, _, requests, state, _ = run_pipeline
    value = output()
    item = value["groups"]["symptoms"]["items"][0]
    item["evidence"].append({"block_id": "P1-B004", "quote": "Không sốt"})
    _set_output(state, value)
    result = asyncio.run(pipeline.run(content))
    assert result.status == "succeeded" and len(result.groups) == 5
    (symptom,) = result.groups["symptoms"]["items"]
    assert symptom["verified"] and symptom["assertion"] == "negated"
    assert len(symptom["evidence"]) == 2 and not symptom["single_citation_eligible"]
    assert result.groups["allergies"] == {"status": "not_mentioned", "items": []}
    assert result.metadata["request_count"] == len(requests) == 1
    assert result.metadata["model_version"] == "test-version"
    assert result.metadata["token_usage_by_response"] == [{"input": 12}]


@pytest.mark.parametrize(
    ("group", "item"),
    [
        ("allergies", _item("sốt", "P1-B003", "sốt")),
        ("symptoms", _item("sốt", "P1-B003", "sốt")),
        ("symptoms", _item("sốt", "P1-B003", "Không sốt", "conflicting")),
        ("medications", _item("Aspirin", "P2-B007", "Aspirin")),
        ("medications", _item("Amlodipine", "P2-B004", "Amlodipine", dose="10 mg")),
        ("test_times", _item("Amlodipine", "P2-B004", "Amlodipine")),
    ],
)
def test_semantic_error_rejected_whole_result(run_pipeline, group, item):
    _, content, _, requests, state, config = run_pipeline
    pipeline = ExtractionPipeline(replace(config, max_retries=0))
    value = output()
    value["groups"][group] = {"status": "documented", "items": [item]}
    _set_output(state, value)
    with pytest.raises(PipelineError, match="SEMANTIC_VALIDATION_FAILED") as err:
        asyncio.run(pipeline.run(content))
    assert err.value.request_count == len(requests) == 1


def test_semantic_family_dates_proposed_and_conflicting():
    from app.modules.extraction.real_ai.extraction_schema import Group
    from app.modules.extraction.real_ai.pipeline import _ground_group
    from app.modules.extraction.real_ai.validation import SemanticValidationError

    def draw(c):
        for y, value in zip(
            [450, 425, 400, 375, 350, 325, 300, 275],
            [
                "Mẹ có tiền sử hen",
                "Không dị ứng Penicillin",
                "Nhập viện 01/12",
                "Xét nghiệm 02/12",
                "Đề xuất Aspirin",
                "Sốt",
                "Không sốt",
                "Dị ứng Penicillin",
            ],
            strict=True,
        ):
            c.drawString(40, y, value)

    doc = parse_pdf(pdf(draw))

    def check(group, item):
        return _ground_group(
            doc,
            group,
            Group.model_validate({"status": "documented", "items": [item]}),
            "local",
        )

    check("medical_history", _item("hen", "P1-B001", "Mẹ có tiền sử hen", subject="Mẹ"))
    check(
        "allergies",
        _item("Penicillin", "P1-B002", "Không dị ứng Penicillin", "negated"),
    )
    check("test_times", _item("02/12", "P1-B004", "Xét nghiệm 02/12"))
    item = _item("sốt", "P1-B006", "Sốt", "conflicting")
    item["evidence"].append({"block_id": "P1-B007", "quote": "Không sốt"})
    assert check("symptoms", item)["items"][0]["assertion"] == "conflicting"
    for group, item in [
        ("medical_history", _item("hen", "P1-B001", "Mẹ có tiền sử hen")),
        ("medications", _item("Aspirin", "P1-B005", "Đề xuất Aspirin")),
        ("test_times", _item("01/12", "P1-B003", "Nhập viện 01/12")),
    ]:
        with pytest.raises(SemanticValidationError):
            check(group, item)


@pytest.mark.parametrize("second_status", ["success", "wrong", "missing"])
def test_pipeline_repairs_only_failed_groups(run_pipeline, second_status, caplog):
    pipeline, content, _, requests, state, _ = run_pipeline
    broken = output()
    broken["groups"]["medications"] = {
        "status": "documented",
        "items": [_item("Amlodipine", "P2-B004", "bad quote")],
    }
    repaired = output()
    repaired["groups"]["symptoms"] = {"status": "not_mentioned", "items": []}
    if second_status != "missing":
        repaired["groups"]["medications"] = {
            "status": "documented",
            "items": [
                _item(
                    "Amlodipine",
                    "P2-B004",
                    "Amlodipine" if second_status == "success" else "still wrong",
                )
            ],
        }
        repaired["groups"]["medications"]["items"][0]["evidence"].append(
            {"block_id": "P2-B006", "quote": "Đang dùng"}
        )
    _set_output(state, broken)

    async def switch(request):
        if len(requests) == 2:
            assert (
                "medications"
                in json.loads(request.content)["systemInstruction"]["parts"][0]["text"]
            )
            _set_output(state, repaired)

    state["transport_failure"] = switch
    if second_status == "success":
        result = asyncio.run(pipeline.run(content))
        assert result.groups["symptoms"]["items"][0]["value"] == "Không sốt"
        assert result.groups["medications"]["items"][0]["value"] == "Amlodipine"
        assert result.metadata["request_count"] == 2
    else:
        with pytest.raises(PipelineError, match="UNVERIFIED_SOURCE") as err:
            asyncio.run(pipeline.run(content))
        assert err.value.request_count == 2
    assert len(requests) == 2
    assert (
        "stage=grounding group=medications item_index=0 rule_id=SOURCE_NOT_VERIFIED"
        in caplog.text
    )
    assert "retry=True" in caplog.text
    assert "bad quote" not in caplog.text
    assert "Amlodipine" not in caplog.text
    if second_status == "missing":
        assert "rule_id=REPAIR_EMPTY" in caplog.text


@pytest.mark.parametrize("bad_schema", [True, False])
def test_safe_rejection_diagnostics(run_pipeline, caplog, bad_schema):
    _, content, _, requests, state, config = run_pipeline
    value = output()
    item = _item("Amlodipine", "P2-B004", "Amlodipine")
    if bad_schema:
        item["assertion"] = "private-value"
        item["secret-field"] = "private"
    value["groups"]["medications"] = {"status": "documented", "items": [item]}
    _set_output(state, value)
    with pytest.raises(PipelineError):
        asyncio.run(ExtractionPipeline(replace(config, max_retries=0)).run(content))
    assert len(requests) == 1
    rule = "ITEM_SCHEMA_INVALID" if bad_schema else "MEDICATION_NOT_CURRENT"
    assert f"group=medications item_index=0 rule_id={rule}" in caplog.text
    assert "requests=1 elapsed_ms=" in caplog.text
    assert "retry=False" in caplog.text
    assert "tokens={'input': 12}" in caplog.text
    for private in (
        "Amlodipine",
        "fake-test-key",
        "private-value",
        "secret-field",
        "Không sốt",
    ):
        assert private not in caplog.text


@pytest.mark.parametrize("status", [401, 403, 429, 504])
def test_pipeline_never_retries_permanent_or_timeout_errors(run_pipeline, status):
    pipeline, content, _, requests, state, _ = run_pipeline
    state.update(status=status, body={"error": {"code": status, "message": "private"}})
    with pytest.raises(PipelineError) as err:
        asyncio.run(pipeline.run(content))
    assert err.value.request_count == len(requests) == 1
    assert err.value.http_status == status


@pytest.mark.parametrize(
    "first", ["bad_json", "unavailable", "rate_limit", "rate_wait"]
)
def test_retry_transport_and_structured_output(run_pipeline, first):
    pipeline, content, _, requests, state, _ = run_pipeline
    if first == "bad_json":
        state["body"] = response("{")
    elif first == "unavailable":
        state.update(status=503, body={"error": {"code": 503}})
    else:
        state.update(
            status=429,
            body={
                "error": {
                    "code": 429,
                    "details": [
                        {
                            "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                            "reason": "RATE_LIMIT_EXCEEDED",
                        },
                    ],
                }
            },
            headers={"Retry-After": "60" if first == "rate_wait" else "0"},
        )

    async def switch(_):
        if len(requests) == 2:
            state["status"] = 200
            _set_output(state, output())

    state["transport_failure"] = switch
    if first == "rate_wait":
        with pytest.raises(PipelineError, match="EXTRACTION_RATE_LIMIT"):
            asyncio.run(pipeline.run(content))
        assert len(requests) == 1
    else:
        result = asyncio.run(pipeline.run(content))
        assert result.metadata["request_count"] == len(requests) == 2


def test_pipeline_deadline_and_unsupported(run_pipeline, monkeypatch):
    _, content, approval, requests, state, config = run_pipeline
    pipeline = ExtractionPipeline(replace(config, timeout_seconds=1))

    from tests.test_gemini_extraction import exercise_deadline

    with pytest.raises(PipelineError, match="EXTRACTION_TIMEOUT") as caught:
        asyncio.run(exercise_deadline(monkeypatch, state, pipeline.run(content), 1))
    assert state["before_deadline"]
    assert caught.value.request_count == 1
    assert len(requests) == 1
    with pytest.raises(DocumentNotApproved):
        asyncio.run(pipeline.run(pdf(scan)))
    monkeypatch.setattr(pipeline._provider, "_prepare", lambda *_: parse_pdf(pdf(scan)))
    with pytest.raises(UnsupportedDocument):
        asyncio.run(pipeline.run(content))
    assert len(requests) == 1


def test_cli_json_and_allowlist(run_pipeline, monkeypatch, tmp_path, capsys):
    _, content, _, requests, state, config = run_pipeline
    path = (
        Path(__file__).parents[2] / "research/medical_record/scripts/run_extraction.py"
    )
    module_spec = importlib.util.spec_from_file_location("mt1_test_cli", path)
    cli = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(cli)
    monkeypatch.setattr(cli, "load_extraction_config", lambda: config)
    value = output()
    value["groups"]["symptoms"]["items"][0]["value"] = "sốt"
    medication = _item("Amlodipine", "P2-B004", "Amlodipine", dose="5 mg")
    medication["evidence"].extend(
        [
            {"block_id": "P2-B005", "quote": "5 mg"},
            {"block_id": "P2-B006", "quote": "Đang dùng"},
        ]
    )
    for group, item in [
        ("medical_history", _item("hen", "P2-B010", "Tiền sử hen")),
        ("medications", medication),
        (
            "allergies",
            _item("Penicillin", "P2-B011", "Không dị ứng Penicillin", "negated"),
        ),
        ("test_times", _item("02/12", "P2-B012", "Xét nghiệm 02/12")),
    ]:
        value["groups"][group] = {"status": "documented", "items": [item]}
    _set_output(state, value)
    pdf_path = tmp_path / "synthetic.pdf"
    out_path = tmp_path / "result.json"
    pdf_path.write_bytes(content)
    assert cli.main(["--pdf", str(pdf_path), "--out", str(out_path)]) == 0
    result = json.loads(out_path.read_text(encoding="utf-8"))
    assert len(result["groups"]) == 5 and result["metadata"]["request_count"] == 1
    assert all(
        group["status"] == "documented" and group["items"][0]["verified"]
        for group in result["groups"].values()
    )
    assert result["groups"]["medications"]["items"][0]["context"]["dose"] == "5 mg"
    assert result["groups"]["allergies"]["items"][0]["assertion"] == "negated"
    from tests.test_mt1_baseline import assert_public_projection

    assert_public_projection(result, content)
    config.manifest.unlink()
    denied = tmp_path / "denied.json"
    assert cli.main(["--pdf", str(pdf_path), "--out", str(denied)]) == 3
    assert not denied.exists() and len(requests) == 1
    streams = capsys.readouterr()
    assert "EXTRACTION_NOT_ALLOWED" in streams.err
    assert "fake-test-key" not in streams.out + streams.err


def test_cli_opt_in_diagnostics_and_replay(run_pipeline, monkeypatch, tmp_path, capsys):
    import time

    from cryptography.fernet import Fernet

    _, content, _, requests, state, config = run_pipeline
    path = (
        Path(__file__).parents[2] / "research/medical_record/scripts/run_extraction.py"
    )
    spec = importlib.util.spec_from_file_location("mt1_diagnostics_cli", path)
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    experiments = tmp_path / "experiments"
    monkeypatch.setattr(cli, "_EXPERIMENTS", experiments)
    monkeypatch.setattr(
        cli, "load_extraction_config", lambda: replace(config, max_retries=0)
    )
    value = output()
    value["groups"]["symptoms"]["items"][0]["assertion"] = "present"
    _set_output(state, value)
    pdf_path = tmp_path / "synthetic.pdf"
    pdf_path.write_bytes(content)
    out = tmp_path / "result.json"
    diag = experiments / "diagnostics.json"
    args = ["--pdf", str(pdf_path), "--out", str(out)]
    assert cli.main(args) == 4
    assert not experiments.exists() and not out.exists()
    monkeypatch.delenv("MT1_DIAGNOSTICS_KEY", raising=False)
    assert cli.main([*args, "--diagnostics-out", str(diag)]) == 2
    assert not diag.exists()
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("MT1_DIAGNOSTICS_KEY", key)
    monkeypatch.setenv("MT1_DIAGNOSTICS_EXPIRES_AT", str(int(time.time()) + 600))
    assert cli.main([*args, "--diagnostics-out", str(tmp_path / "outside.json")]) == 2
    assert len(requests) == 1
    assert cli.main([*args, "--diagnostics-out", str(diag)]) == 4
    assert b"raw_text" not in diag.read_bytes()
    artifact = cli._read_capture(diag)
    assert artifact["status"] == "rejected" and not out.exists()
    assert len(requests) == 2
    response = artifact["events"][0]
    assert json.loads(response["raw_text"]) == value
    assert response["schema"] == "accepted" and response["parsed"] == value
    assert response["tokens"] == {"input": 12}
    failure = next(e for e in artifact["events"] if e.get("semantic") == "rejected")
    assert failure["rule_id"] == "POLARITY_MISMATCH" and failure["group"] == "symptoms"
    assert failure["grounding"] == "passed" and failure["resolved_evidence"]
    replay = experiments / "replay.json"
    assert (
        cli.main([*args, "--diagnostics-out", str(replay), "--replay-from", str(diag)])
        == 4
    )
    assert cli._read_capture(replay)["request_count"] == 0
    monkeypatch.setenv("MT1_DIAGNOSTICS_KEY", Fernet.generate_key().decode())
    assert cli.main([*args, "--replay-from", str(diag)]) == 2
    monkeypatch.setenv("MT1_DIAGNOSTICS_KEY", key)
    assert cli.main(["--purge-expired", str(replay)]) == 2
    assert replay.exists()
    with monkeypatch.context() as scope:
        scope.setattr(cli.time, "time", lambda: artifact["expires_at"])
        with pytest.raises(ValueError, match="Expired"):
            cli._read_capture(diag)
        assert cli.main(["--purge-expired", str(replay)]) == 0
        assert not replay.exists() and diag.exists()
    assert not out.exists() and len(requests) == 2
    stdout, stderr = capsys.readouterr()
    assert "Không sốt" not in stdout + stderr and "fake-test-key" not in stdout + stderr
    config.manifest.unlink()
    assert cli.main([*args, "--replay-from", str(diag)]) == 3
    assert len(requests) == 2


@pytest.mark.parametrize("row_gap,accepted", [(15, True), (65, False)])
def test_semantic_context_crosses_only_adjacent_wrapped_lines(row_gap, accepted):
    from app.modules.extraction.real_ai.extraction_schema import Group
    from app.modules.extraction.real_ai.pipeline import _ground_group
    from app.modules.extraction.real_ai.validation import SemanticValidationError

    def draw(c):
        c.drawString(40, 450, "Người bệnh chóng mặt từ")
        c.drawString(40, 450 - row_gap, "ngày 01/12/2026")

    item = _item(
        "chóng mặt", "P1-B001", "Người bệnh chóng mặt từ", time="từ ngày 01/12/2026"
    )
    item["evidence"].append({"block_id": "P1-B002", "quote": "ngày 01/12/2026"})
    doc = parse_pdf(pdf(draw))
    group = Group.model_validate({"status": "documented", "items": [item]})
    if accepted:
        result = _ground_group(doc, "symptoms", group, "local")
        assert len(result["items"][0]["evidence"]) == 2
    else:
        with pytest.raises(SemanticValidationError) as err:
            _ground_group(doc, "symptoms", group, "local")
        assert err.value.rule_id == "CONTEXT_NOT_SUPPORTED"


def test_diagnostic_schema_failure_without_sdk_usage(run_pipeline):
    _, content, _, requests, state, config = run_pipeline
    state["body"] = response("{")
    events = []
    with pytest.raises(PipelineError, match="INVALID_EXTRACTION"):
        asyncio.run(
            ExtractionPipeline(replace(config, max_retries=0)).run(
                content, diagnostics=events
            )
        )
    assert len(requests) == 1
    (event,) = events
    assert event["schema"] == "rejected" and event["raw_text"] == "{"
    assert event["tokens"] is None


@pytest.mark.parametrize("row_gap,accepted", [(15, True), (65, False)])
def test_semantic_negation_crosses_only_adjacent_wrapped_lines(row_gap, accepted):
    from app.modules.extraction.real_ai.extraction_schema import Group
    from app.modules.extraction.real_ai.pipeline import _ground_group
    from app.modules.extraction.real_ai.validation import SemanticValidationError

    def draw(c):
        c.drawString(40, 450, "Người bệnh không ghi")
        c.drawString(40, 450 - row_gap, "nhận dị ứng hải sản.")

    item = _item("dị ứng hải sản", "P1-B001", "Người bệnh không ghi", "negated")
    item["evidence"].append({"block_id": "P1-B002", "quote": "nhận dị ứng hải sản."})
    doc = parse_pdf(pdf(draw))
    group = Group.model_validate({"status": "documented", "items": [item]})
    if accepted:
        result = _ground_group(doc, "allergies", group, "local")
        assert len(result["items"][0]["evidence"]) == 2
    else:
        with pytest.raises(SemanticValidationError) as err:
            _ground_group(doc, "allergies", group, "local")
        assert err.value.rule_id == "POLARITY_MISMATCH"


def test_duplicate_assertions_record_conflicting_item():
    from app.modules.extraction.real_ai.extraction_schema import Group
    from app.modules.extraction.real_ai.pipeline import _ground_group
    from app.modules.extraction.real_ai.validation import SemanticValidationError

    def draw(c):
        c.drawString(40, 450, "Có sốt.")
        c.drawString(40, 420, "Không sốt.")

    items = [
        _item("sốt", "P1-B001", "Có sốt."),
        _item("sốt", "P1-B002", "Không sốt.", "negated"),
    ]
    group = Group.model_validate({"status": "documented", "items": items})
    events = []
    with pytest.raises(SemanticValidationError):
        _ground_group(parse_pdf(pdf(draw)), "symptoms", group, "local", events)
    (event,) = events
    assert event["rule_id"] == "DUPLICATE_ASSERTION_CONFLICT"
    assert event["item_index"] == 1


def test_deadline_exhausted_in_preparation(run_pipeline, monkeypatch):
    from app.modules.extraction.real_ai import pipeline as module

    _, content, _, requests, _, config = run_pipeline
    pipeline = ExtractionPipeline(replace(config, timeout_seconds=1))
    prepare = pipeline._provider._prepare
    now = 0.0

    def delayed(*args):
        nonlocal now
        doc = prepare(*args)
        now += 1.01
        return doc

    monkeypatch.setattr(module, "monotonic", lambda: now)
    monkeypatch.setattr(pipeline._provider, "_prepare", delayed)
    with pytest.raises(PipelineError, match="EXTRACTION_TIMEOUT") as caught:
        asyncio.run(pipeline.run(content))
    assert caught.value.request_count == 0 and not requests
