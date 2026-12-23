"""Isolated semantic ablation. No network or external clinical data."""

import json
from pathlib import Path

import pytest

from app.core.extraction_config import DocumentNotApproved
from app.modules.extraction.real_ai import parse_pdf
from app.modules.extraction.real_ai.extraction_schema import parse_extraction_json
from app.modules.extraction.real_ai.pipeline import _ground_group
from app.modules.extraction.real_ai.validation import SemanticValidationError


@pytest.fixture
def bench(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).parents[2] / "research/medical_record/scripts")
    )
    import benchmark_semantic

    return benchmark_semantic


def test_draft_split_is_reproducible_and_counts_all_cases(bench, tmp_path, monkeypatch):
    from prepare_dev import prepare

    monkeypatch.setattr(bench, "DEV", tmp_path / "dev")
    prepare(bench.DEV)
    prepare(tmp_path / "copy")
    assert (bench.DEV / "manifest.json").read_bytes() == (
        tmp_path / "copy/manifest.json"
    ).read_bytes()
    results = list(bench.development(None))
    assert len(results) == 24
    for row in results:
        assert len({r["raw_sha256"] for r in row.values()}) == 1
        assert len({r["sha256"] for r in row.values()}) == 1
        assert len({r["label_sha256"] for r in row.values()}) == 1
        a = row["A"]
        if a["status"] == "unsupported":
            continue
        doc = parse_pdf((bench.DEV / (a["id"] + ".pdf")).read_bytes())
        rejected = []
        for name, group in parse_extraction_json(bench.mock_response(a["id"])).groups:
            try:
                _ground_group(doc, name, group, "local")
            except SemanticValidationError as exc:
                rejected.append(exc.rule_id)
        assert (row["C+"]["status"] == "rejected") == bool(rejected)
        translated = {
            "MEDICATION_NOT_CURRENT": "REVIEW_MEDICATION_STATUS",
            "TEST_TIME_NOT_SUPPORTED": "REVIEW_TEST_TIME",
            "FAMILY_SUBJECT_REQUIRED": "REVIEW_FAMILY_SUBJECT",
        }
        assert {translated.get(rule, rule) for rule in rejected} <= {
            e["rule_id"] for e in row["C+"]["items"]
        }
    for mode in "ABC":
        totals = bench.summarize([r[mode] for r in results])
        assert totals["cases"] == 24 and totals["status"]["unsupported"] == 6
        assert totals["micro"]["fn"] >= 7
    assert results[5]["A"]["status"] == "rejected"
    assert results[5]["B"]["status"] == results[5]["C"]["status"] == "success"
    assert results[17]["C"]["items"][0]["rule_id"] == "VALUE_NOT_SUPPORTED"
    empty = list(bench.development(tmp_path / "absent"))
    summary = bench.summarize([r["A"] for r in empty])
    assert summary["status"] == {"unsupported": 6, "missing_replay": 18}
    assert "micro" not in summary


def test_offline_metrics_and_guards(bench, tmp_path, monkeypatch):
    from prepare_dev import CASES, build

    data, gold = build(5, *CASES[4])
    raw = bench.mock_response("DEV005")
    for row in bench.run_case("test", data, gold, raw).values():
        summary = bench.summarize([row])
        assert summary["micro"]["f1"] == summary["citation_exact_rate"] == 1
    for row in bench.run_case("test", data, None, raw).values():
        assert "micro" not in bench.summarize([row])
    for row in bench.run_case(
        "test", data, gold, raw.replace("P1-B001", "P1-B999")
    ).values():
        assert row["items"][0]["rule_id"] == "SOURCE_NOT_VERIFIED"
        assert bench.summarize([row])["micro"]["fn"] == 1
    for row in bench.run_case("test", data, gold, "{}").values():
        assert row["status"] == "invalid_response"
    wrong = raw.replace("negated", "present")
    results = bench.run_case("test", data, gold, wrong)
    assert bench.summarize([results["B"]])["false_accept"] == 1
    assert bench.summarize([results["A"]])["false_accept"] == 0
    assert bench.summarize([results["B"]])["micro"]["f1"] == 0
    assert bench.summarize([results["B"]])["citation_exact_rate"] == 0
    monkeypatch.setattr(bench, "ROOT", tmp_path)
    with pytest.raises(DocumentNotApproved):
        bench.approved_raw(data, tmp_path / "missing.json")


def test_duplicate_conflict_and_missing_evidence(bench):
    from prepare_dev import CASES, build

    data, gold = build(19, *CASES[18])
    parsed = json.loads(bench.mock_response("DEV019"))
    items = parsed["groups"]["symptoms"]["items"]
    item = items.pop()
    for assertion, ev in zip(("present", "negated"), item["evidence"], strict=True):
        items.append(item | {"assertion": assertion, "evidence": [ev]})
    cases = bench.run_case("test", data, gold, json.dumps(parsed))
    assert cases["B"]["status"] == "success"
    for mode in ("A", "C", "C+"):
        assert cases[mode]["items"][1]["rule_id"] == "DUPLICATE_ASSERTION_CONFLICT"
    items[1]["evidence"] = []
    assert all(
        r["status"] == "invalid_response"
        for r in bench.run_case("test", data, gold, json.dumps(parsed)).values()
    )


@pytest.mark.parametrize("gap,expected", [(15, "success"), (65, "rejected")])
def test_candidate_c_respects_wrapped_context(bench, gap, expected):
    from tests.test_gemini_extraction import output
    from tests.test_grounded_pipeline import _item
    from tests.test_real_ai import pdf

    def draw(c):
        c.drawString(40, 450, "Người bệnh chóng mặt từ")
        c.drawString(40, 450 - gap, "ngày 01/12/2026")

    item = _item(
        "chóng mặt", "P1-B001", "Người bệnh chóng mặt từ", time="từ ngày 01/12/2026"
    )
    item["evidence"].append({"block_id": "P1-B002", "quote": "ngày 01/12/2026"})
    response = output()
    response["groups"]["symptoms"]["items"] = [item]
    cases = bench.run_case("test", pdf(draw), None, json.dumps(response))
    assert cases["A"]["status"] == cases["C"]["status"] == expected
    assert cases["B"]["status"] == "success"


def test_saved_replay_pins_versions_and_path(bench, tmp_path, monkeypatch):
    import run_extraction as cli

    monkeypatch.setattr(cli, "_EXPERIMENTS", tmp_path)
    path = tmp_path / "one.json"
    event = {"stage": "response", "raw_text": "{}", "schema": "accepted"}
    record = {
        "document_sha256": "digest",
        "run_mode": "live",
        "model": bench.MODEL,
        "prompt_version": bench.PROMPT_VERSION,
        "parser_version": bench.PARSER_VERSION,
        "schema_version": bench.SCHEMA_VERSION,
        "events": [event],
    }
    path.write_text(json.dumps(record))
    assert bench.read_replay(path, "digest", bench.MODEL) == event
    for change in (
        {"model": "other"},
        {"run_mode": "mock"},
        {"document_sha256": "other"},
        {"parser_version": "other"},
        {"schema_version": "other"},
        {"prompt_version": "other"},
        {"events": [event, event]},
    ):
        path.write_text(json.dumps(record | change))
        with pytest.raises(ValueError):
            bench.read_replay(path, "digest", bench.MODEL)
    with pytest.raises(ValueError):
        bench.read_replay(tmp_path.parent / "outside.json", "digest", bench.MODEL)


def test_live_cohort_uses_first_full_response_and_keeps_costs(
    bench, tmp_path, monkeypatch
):
    import hashlib

    import run_extraction as cli
    from prepare_dev import CASES, build

    monkeypatch.setattr(cli, "_EXPERIMENTS", tmp_path)
    monkeypatch.setattr(bench, "LIVE", tmp_path)
    data, gold = build(5, *CASES[4])
    digest = hashlib.sha256(data).hexdigest()
    path = tmp_path / "sample.json"
    full = {
        "stage": "response",
        "schema": "accepted",
        "raw_text": bench.mock_response("DEV005"),
        "tokens": {"input": 7, "output": 4},
    }
    record = {
        "document_sha256": digest,
        "run_mode": "live",
        "model": bench.MODEL,
        "pipeline_key": bench.BASELINE_KEY,
        "pipeline_version": bench.PIPELINE_VERSION,
        "prompt_version": bench.PROMPT_VERSION,
        "parser_version": bench.PARSER_VERSION,
        "schema_version": bench.SCHEMA_VERSION,
        "request_count": 2,
        "elapsed_ms": 430,
        "events": [full, full | {"raw_text": "repair"}],
    }
    path.write_text(json.dumps(record))
    with pytest.raises(DocumentNotApproved):
        bench.recorded_case(data, path)
    (tmp_path / "manifest.local.json").write_text(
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
    raw, status, meta = bench.recorded_case(data, path)
    assert raw == full["raw_text"] and status is None
    rows = bench.run_case("test", data, gold, raw, status)
    rows["live"] = meta
    costs = bench.live_summary([rows])
    assert costs["requests"] == 2 and costs["known_tokens"] == {
        "input": 14,
        "output": 8,
    }
    for change in [
        {"pipeline_key": "other"},
        {"pipeline_version": "old"},
        {"request_count": 1},
    ]:
        path.write_text(json.dumps(record | change))
        with pytest.raises(ValueError):
            bench.recorded_case(data, path)
    path.write_text(
        json.dumps(record | {"events": [], "code": "EXTRACTION_UNAVAILABLE"})
    )
    raw, status, meta = bench.recorded_case(data, path)
    assert raw is None and status == "provider_error"
    failed = bench.run_case("other", data, gold, raw, status)
    summary = bench.summarize([rows["A"], failed["A"]])
    assert summary["success_rate"] == 0.5
    assert summary["micro"]["fn"] == 1
    assert summary["micro"]["precision"] == 1
    assert summary["micro"]["recall"] == 0.5
    assert summary["citation_exact_rate"] == 1


@pytest.mark.parametrize("number", [6, 8, 12, 15])
def test_candidate_evidence_and_public_projection(bench, number):
    from datetime import UTC, datetime
    from uuid import uuid4

    from prepare_dev import CASES, build

    from app.modules.extraction.provider import (
        ExtractionResult,
        UnverifiedSourceError,
        adapt_grounded_groups,
    )
    from app.modules.extraction.real_ai.pipeline import _citation_json
    from app.modules.extraction.router import ExtractionSuccess
    from app.modules.extraction.service import _validate_result
    from app.modules.reports.sources import _medical

    content, gold = build(number, *CASES[number - 1])
    doc = parse_pdf(content)
    raw = bench.mock_response(f"DEV{number:03}")
    row = bench.run_case("candidate", content, gold, raw)["C+"]
    assert row["status"] == "success"
    assert all(e["complete_evidence"] for e in row["items"])
    ident = uuid4()
    groups = {}
    for name, g in parse_extraction_json(raw).groups:
        projected = []
        for item in g.items:
            evidence = [
                _citation_json(bench.ground_evidence(doc, e), str(ident))
                for e in item.evidence
            ]
            projected.append(item.model_dump() | {"evidence": evidence})
        groups[name] = {"items": projected}
    if number in (12, 15):
        partial = json.loads(raw)
        group = "medications" if number == 12 else "test_times"
        partial["groups"][group]["items"][0]["evidence"].pop(0)
        rows = bench.run_case("partial", content, gold, json.dumps(partial))
        assert rows["C"]["status"] == "success"
        assert bench.summarize([rows["C"]])["evidence_complete_rate"] == 0
        assert rows["C+"]["status"] == "rejected"
        assert rows["C+"]["items"][0]["rule_id"].startswith("REVIEW_")
        with pytest.raises(UnverifiedSourceError, match="Unverified multi-region"):
            adapt_grounded_groups(groups, ident)
        groups[group] = _ground_group(
            doc, group, getattr(parse_extraction_json(raw).groups, group), str(ident)
        )
    adapted = adapt_grounded_groups(groups, ident)
    verified = _validate_result(
        ExtractionResult("gemini", "succeeded", adapted), ident, 1, content
    )
    api = ExtractionSuccess(
        document_id=ident, source="gemini", status="succeeded", groups=verified
    ).model_dump(mode="json")
    report = _medical(
        {
            "document_id": ident,
            "extraction_status": "succeeded",
            "groups": api["groups"],
            "page_count": 1,
            "extraction_updated": datetime.now(UTC),
            "extraction_provider": "gemini",
            "extraction_pipeline_key": "a" * 64,
            "document_digest": "b" * 64,
        }
    )
    assert [f.value for f in report.facts] == {
        6: ["ho", "khó thở"],
        8: ["tăng huyết áp (Mẹ bệnh nhân)"],
        12: ["Metformin"],
        15: ["12/12/2026"],
    }[number]
    if number in (12, 15):
        primary = report.facts[0].citation
        (extra,) = report.facts[0].additional_citations
        assert primary.rect != extra.rect
        assert (primary.sourceText, extra.sourceText) == {
            12: ("Thuốc đang sử dụng", "Metformin"),
            15: ("Ngày lấy mẫu", "12/12/2026"),
        }[number]


@pytest.mark.parametrize(
    "number,field,value",
    [
        (5, "assertion", "present"),
        (6, "assertion", "negated"),
        (8, "subject", "bệnh nhân"),
        (8, "assertion", "negated"),
        (8, "subject", None),
        (11, "value", "Metformin"),
        (13, "dose", "10 mg"),
        (16, "value", "01/12"),
    ],
)
def test_candidate_still_blocks_counterexamples(bench, number, field, value):
    from prepare_dev import CASES, build

    content, gold = build(number, *CASES[number - 1])
    raw = json.loads(bench.mock_response(f"DEV{number:03}"))
    item = next(g["items"][0] for g in raw["groups"].values() if g["items"])
    target = item if field in item else item["context"]
    target[field] = value
    assert (
        bench.run_case("negative", content, gold, json.dumps(raw))["C+"]["status"]
        == "rejected"
    )


def test_normalized_matching_does_not_erase_meaning(bench):
    import unicodedata

    from prepare_dev import CASES, build

    for n in (13, 16):
        _, gold = build(n, *CASES[n - 1])
        base = gold[0]
        group = base["group"]
        match = bench.normalized_identity
        if n == 13:
            same = base | {"value": "A   5 mg"}
            assert match(group, base) != match(group, base | {"value": "A 15 mg"})
        else:
            same = base | {"context": base["context"] | {"time": "08:30"}}
        assert match(group, base) == match(group, same)
        for key, change in [
            ("time", "08:31"),
            ("subject", "Bố"),
            ("dose", "50 mg"),
            ("dose", "5 g"),
        ]:
            assert match(group, base) != match(
                group, same | {"context": same["context"] | {key: change}}
            )
        for assertion in ("uncertain", "negated", "conflicting"):
            assert match(group, base) != match(group, same | {"assertion": assertion})
    _, gold = build(8, *CASES[7])
    row = gold[0]
    assert match(row["group"], row) == match(
        row["group"], row | {"value": unicodedata.normalize("NFD", row["value"])}
    )


def test_candidate_rejects_unrelated_date_cell(bench):
    from tests.test_real_ai import pdf

    def draw(c):
        c.grid([20, 180, 370], [450, 410, 370])
        c.drawString(30, 425, "Ngày lấy mẫu")
        c.drawString(190, 425, "01/12/2026")
        c.drawString(30, 385, "Ngày nhập viện")
        c.drawString(190, 385, "12/12/2026")

    raw = json.loads(bench.mock_response("DEV015"))
    evidence = raw["groups"]["test_times"]["items"][0]["evidence"]
    evidence[1]["block_id"] = "P1-B004"
    row = bench.run_case("wrong-row", pdf(draw), None, json.dumps(raw))["C+"]
    assert row["items"][0]["grounded"]
    assert row["items"][0]["rule_id"] == "REVIEW_TEST_TIME"


def test_candidate_withholds_negation_hidden_in_emphasis(bench):
    from tests.test_gemini_extraction import output
    from tests.test_grounded_pipeline import _item
    from tests.test_real_ai import pdf

    source = "Không những không ho mà còn khó thở."
    raw = output()
    raw["groups"]["symptoms"]["items"] = [_item("ho", "P1-B001", source)]
    doc = pdf(lambda c: c.drawString(25, 450, source))
    assert (
        bench.run_case("ambiguous", doc, None, json.dumps(raw))["C+"]["status"]
        == "rejected"
    )
