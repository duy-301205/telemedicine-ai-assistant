"""Synthetic inputs only. Never instantiate a Gemini client."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from app.modules.extraction.real_ai import parse_pdf
from tests.test_grounded_pipeline import _item
from tests.test_real_ai import pdf


@pytest.fixture
def trial(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).parents[2] / "research/medical_record/scripts")
    )
    import fr17_trial

    return fr17_trial


def document(*lines):
    def draw(c):
        for i, line in enumerate(lines):
            c.drawString(40, 450 - 40 * i, line)

    return parse_pdf(pdf(draw))


def raw(name, *items):
    groups = {
        g: dict(status="not_mentioned", items=[])
        for g in (
            "medications",
            "medical_history",
            "symptoms",
            "allergies",
            "test_times",
        )
    }
    if items:
        groups[name] = dict(status="documented", items=items)
    return json.dumps(dict(groups=groups))


def med(value, n, quote, **kw):
    return _item(value, f"P1-B{n:03}", quote, **kw) | dict(
        status="home_current", route=None, frequency=None, formulation=None
    )


def test_isolation_schema_and_repair(trial):
    doc = document("A", "B", "C")
    a, b, c = [med(v, n, v) for n, v in enumerate("ABC", 1)]
    data = raw("medications", a, b, c)
    assert trial.Response.model_validate_json(data)
    assert trial.Response.model_json_schema()["properties"]["groups"]
    broken = raw("medications", a, b | {"evidence": []}, c)

    def check(result):
        field = result["medications"]
        assert field["status"] == "PARTIAL"
        assert field["issues"] == [(1, "ITEM_SCHEMA_INVALID")]
        assert [x.value for x, _, _ in field["accepted"]] == ["A", "C"]

    check(trial.evaluate(doc, broken, complete=True))
    check(trial.repair_item(doc, broken, "medications", 1, None, complete=True))
    fixed = trial.repair_item(doc, broken, "medications", 1, b, complete=True)
    assert fixed == trial.evaluate(doc, data, complete=True)
    assert fixed["medications"]["status"] == "DOCUMENTED"
    with pytest.raises(ValueError):
        trial.repair_item(doc, broken, "medications", 0, b, complete=True)


@pytest.mark.parametrize(
    "value,block,quote,ctx,reason",
    [
        ("Ho", "fake", "Ho", {}, "SOURCE_ID_INVALID"),
        ("Ho", "P1-B001", "Sốt", {}, "QUOTE_UNRESOLVED"),
        ("Sốt", "P1-B001", "Ho", {}, "VALUE_UNSUPPORTED"),
        ("Ho", "P1-B001", "Ho", {"subject": "Mẹ"}, "ATTRIBUTE_UNSUPPORTED"),
        ("Ho", "P1-B001", "Ho", {"time": "2 ngày"}, "NUMBER_UNIT_MISMATCH"),
    ],
)
def test_rejected(trial, value, block, quote, ctx, reason):
    data = raw("symptoms", _item(value, block, quote, **ctx))
    result = trial.evaluate(document("Ho"), data, complete=True)
    assert result["symptoms"] == dict(
        status="UNVERIFIED", accepted=[], issues=[(0, reason)]
    )
    assert result["allergies"]["status"] == "NOT_MENTIONED"


def test_span_and_coverage(trial):
    doc = document("Ho")
    data = raw("symptoms", _item("Ho", "P1-B001", "Ho"))
    result = trial.evaluate(doc, data, complete=False)
    assert result["allergies"]["status"] == "UNVERIFIED"
    assert result["symptoms"]["status"] == "PARTIAL"
    page = doc.pages[0]
    block = page.blocks[0]
    span = block.spans[0]
    bad = replace(span, rect=replace(span.rect, left=-1))
    broken = replace(block, spans=(bad, *block.spans[1:]))
    doc = replace(doc, pages=(replace(page, blocks=(broken,)),))
    for mode in ("B", "C"):
        assert trial.evaluate(doc, data, complete=True, mode=mode)["symptoms"][
            "issues"
        ] == [(0, "SOURCE_SPAN_INVALID")]


def test_row_and_number(trial):
    doc = document("A", "5 mg")
    p = doc.pages[0]

    def table(start):
        cells = tuple(
            replace(b, kind="cell", table=1, row=i)
            for i, b in enumerate(p.blocks, start)
        )
        return replace(doc, pages=(replace(p, blocks=cells),))

    item = med("A", 1, "A", dose="5 mg")
    item["evidence"].append(dict(block_id="P1-B002", quote="5 mg"))
    data = raw("medications", item)
    assert trial.evaluate(table(2), data, complete=True)["medications"]["issues"] == [
        (0, "ROW_LINK_INVALID")
    ]
    assert (
        trial.evaluate(table(1), data, complete=True)["medications"]["status"]
        == "PARTIAL"
    )
    data = raw("medications", med("A", 1, "A 0,5 mg", dose="5 mg"))
    assert trial.evaluate(document("A 0,5 mg"), data, complete=True)["medications"][
        "issues"
    ] == [(0, "NUMBER_UNIT_MISMATCH")]


def test_semantic_ablation(trial):
    text = "Không sốt"
    data = raw("symptoms", _item("sốt", "P1-B001", text))
    doc = document(text)
    assert (
        trial.evaluate(doc, data, complete=True, mode="B")["symptoms"]["status"]
        == "DOCUMENTED"
    )
    assert trial.evaluate(doc, data, complete=True)["symptoms"]["issues"] == [
        (0, "EXPLICIT_REVERSAL")
    ]
    text = "Không những ho mà còn khó thở."
    data = raw("symptoms", _item("ho", "P1-B001", text))
    assert (
        trial.evaluate(document(text), data, complete=True)["symptoms"]["status"]
        == "DOCUMENTED"
    )
    text = "Metformin đã ngừng từ tháng trước."
    item = med("Metformin", 1, text)
    data = raw("medications", item, item | dict(status="stopped"))
    result = trial.evaluate(document(text), data, complete=True)["medications"]
    assert result["issues"] == [(0, "EXPLICIT_REVERSAL")]
    assert result["accepted"][0][0].status == "stopped"


def test_ctsn(trial):
    title = "Điều trị cụ thể"
    line = "Natri clorid 0,9% 500ml 1 chai/lần truyền tĩnh mạch"
    doc = document(title, line)
    item = med("Natri clorid", 2, line, dose="1 chai/lần") | dict(
        status="ordered",
        formulation="0,9% 500ml",
        route="truyền tĩnh mạch",
        frequency="2 lần/ngày",
    )
    item["evidence"].insert(0, dict(block_id="P1-B001", quote=title))
    result = trial.evaluate(doc, raw("medications", item), complete=True)["medications"]
    obj, refs, warnings = result["accepted"][0]
    assert obj.route == item["route"] and obj.frequency is None and len(refs) == 2
    assert warnings == ["ATTRIBUTE_UNSUPPORTED"] and result["status"] == "PARTIAL"


def test_ordered_without_heading_is_not_complete(trial):
    title = "Điều trị cụ thể"
    line = "Cefuroxime 500mg 1 viên/lần x 1 lần/ngày"
    doc = document(title, line)
    item = med("Cefuroxime", 2, line, dose="1 viên/lần") | dict(
        status="ordered", formulation="500mg", frequency="1 lần/ngày"
    )

    def field():
        return trial.evaluate(doc, raw("medications", item), complete=True)[
            "medications"
        ]

    assert field()["status"] == "PARTIAL"
    assert field()["accepted"][0][2] == ["CHECK_ORDER_SOURCE"]
    item["evidence"].append(dict(block_id="P1-B001", quote=title))
    assert field()["status"] == "DOCUMENTED"


def test_envelope(trial):
    doc = document("Ho")
    for data in ('{"groups":{},"groups":{}}', '{"groups":NaN}', "[]", "{"):
        with pytest.raises(ValueError):
            trial.evaluate(doc, data, complete=True)
    with pytest.raises(ValueError):
        trial.evaluate(doc, raw("symptoms"), complete=True, truncated=True)
    result = trial.evaluate(doc, '{"groups":{"symptoms":null}}', complete=True)
    assert all(f["status"] == "UNVERIFIED" for f in result.values())


def test_retry(trial):
    args = dict(requests=1, elapsed=30, required=10, authorized=True)
    assert trial.retry_delay("429_temporary", retry_after=5, **args) == 5
    assert trial.retry_delay("429_temporary", retry_after=6, **args) is None
    for reason in ("quota", "permission", "config", "EXPLICIT_REVERSAL", "invalid_pdf"):
        assert trial.retry_delay(reason, **args) is None
    for arg in (dict(requests=2), dict(authorized=False), dict(elapsed=45)):
        assert trial.retry_delay("timeout", **(args | arg)) is None
    assert trial.retry_delay("QUOTE_UNRESOLVED", **args) == 0


def test_shared_v4_input(trial):
    line = "Đang dùng A 5 mg và B 10 mg"
    data = raw("medications", _item("A", "P1-B001", line, dose="10 mg"))
    (event,) = trial.compare_v4(document(line), data)
    assert event["A"] == "REVIEW_DOSE_LINK"
    assert event["B"] is event["C"] is None
    assert event["warnings"] == ["CHECK_DOSE_LINK"]
    correct = raw("medications", _item("A", "P1-B001", line, dose="5 mg"))
    (linked,) = trial.compare_v4(document(line), correct)
    assert linked["warnings"] == [] and linked["A"] is None
    text = "Không sốt"
    data = raw("symptoms", _item("sốt", "P1-B001", text))
    (event,) = trial.compare_v4(document(text), data)
    assert event["A"] == "POLARITY_MISMATCH" and event["B"] is None
    assert event["C"] == "EXPLICIT_REVERSAL"


def test_conflicting_items_remain_for_review(trial):
    doc = document("Có sốt", "Không sốt")
    data = raw(
        "symptoms",
        _item("sốt", "P1-B001", "Có sốt"),
        _item("sốt", "P1-B002", "Không sốt", "negated"),
    )
    result = trial.evaluate(doc, data, complete=True)["symptoms"]
    assert len(result["accepted"]) == 2 and result["status"] == "PARTIAL"
    assert all(w == ["CHECK_CONFLICT"] for _, _, w in result["accepted"])


def test_test_time_requires_context(trial):
    doc = document("Ngày lấy mẫu", "08:30")
    item = _item("08:30", "P1-B002", "08:30") | dict(event="collection", test_name=None)

    def check():
        return trial.evaluate(doc, raw("test_times", item), complete=True)["test_times"]

    assert check()["issues"] == [(0, "ATTRIBUTE_UNSUPPORTED")]
    item["evidence"].append(dict(block_id="P1-B001", quote="Ngày lấy mẫu"))
    assert check()["status"] == "DOCUMENTED"


def test_quote_repair_and_ambiguous_source(trial):
    doc = document("Ho, Ho")
    item = _item("Ho", "P1-B001", "Ho")
    data = raw("symptoms", item)
    assert trial.evaluate(doc, data, complete=True)["symptoms"]["issues"] == [
        (0, "QUOTE_UNRESOLVED")
    ]
    fixed = trial.repair_item(
        doc, data, "symptoms", 0, _item("Ho", "P1-B001", "Ho, Ho"), complete=True
    )
    assert fixed["symptoms"]["status"] == "DOCUMENTED"
