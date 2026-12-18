"""Public projection regressions and characterization of the frozen validator A."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.modules.extraction.provider import (
    ExtractionResult,
    _format_display_value,
    adapt_grounded_groups,
)
from app.modules.extraction.real_ai import parse_pdf
from app.modules.extraction.real_ai.extraction_schema import Group
from app.modules.extraction.real_ai.pipeline import _ground_group
from app.modules.extraction.real_ai.validation import SemanticValidationError
from app.modules.extraction.router import ExtractionSuccess
from app.modules.extraction.service import _validate_result
from app.modules.reports.sources import _medical
from tests.test_grounded_pipeline import _item
from tests.test_real_ai import pdf


def assert_public_projection(result, content):
    ident = uuid4()
    groups = adapt_grounded_groups(result["groups"], ident)
    validated = _validate_result(
        ExtractionResult("gemini", "succeeded", groups), ident, 2, content
    )
    api = ExtractionSuccess(
        document_id=ident, source="gemini", status="succeeded", groups=validated
    ).model_dump(mode="json")
    report = _medical(
        {
            "document_id": ident,
            "extraction_status": "succeeded",
            "groups": api["groups"],
            "page_count": 2,
            "extraction_updated": datetime.now(UTC),
            "extraction_provider": "gemini",
            "extraction_pipeline_key": "a" * 64,
            "document_digest": "b" * 64,
        }
    )
    symptom = api["groups"]["symptoms"][0]
    assert symptom["value"] == "Không sốt"
    assert symptom["citation"]["source_text"] == "Không sốt"
    assert api["groups"]["allergies"][0]["value"] == "Phủ định: Penicillin"
    assert [f.value for f in report.facts] == [
        item["value"] for group in api["groups"].values() for item in group
    ]
    assert all(f.citation.documentId == ident for f in report.facts)


@pytest.mark.parametrize(
    "value,assertion,context,expected",
    [
        ("sốt", "negated", {}, "Không sốt"),
        ("Không sốt", "negated", {}, "Không sốt"),
        ("Chưa ghi nhận sốt", "negated", {}, "Chưa ghi nhận sốt"),
        ("Phủ nhận ho", "negated", {}, "Phủ nhận ho"),
        ("Bệnh nhân không sốt", "negated", {}, "Bệnh nhân không sốt"),
        (
            "hen",
            "uncertain",
            {"subject": "Mẹ bệnh nhân"},
            "Chưa chắc chắn: hen (Mẹ bệnh nhân)",
        ),
        ("ho", "conflicting", {"time": "3 ngày"}, "Mâu thuẫn: ho (3 ngày)"),
        ("A 15 mg", "present", {"dose": "5 mg"}, "A 15 mg (5 mg)"),
    ],
)
def test_projection(value, assertion, context, expected):
    assert (
        _format_display_value(
            {"value": value, "assertion": assertion, "context": context}
        )
        == expected
    )


@pytest.mark.parametrize(
    "group,source,value,context,rule",
    [
        ("symptoms", "Không những ho mà còn khó thở.", "ho", {}, "POLARITY_MISMATCH"),
        (
            "medical_history",
            "Mẹ bệnh nhân có tiền sử tăng huyết áp.",
            "tăng huyết áp",
            {"subject": "Mẹ bệnh nhân"},
            "FAMILY_SUBJECT_REQUIRED",
        ),
        (
            "medications",
            "Metformin đã ngừng từ tháng trước.",
            "Metformin",
            {},
            "MEDICATION_NOT_CURRENT",
        ),
        ("medical_history", "THA", "tăng huyết áp", {}, "VALUE_NOT_SUPPORTED"),
        ("medications", "Đang dùng A 5 mg và B 10 mg", "A", {"dose": "10 mg"}, None),
    ],
)
def test_characterize_validator_a(group, source, value, context, rule):
    doc = parse_pdf(pdf(lambda c: c.drawString(25, 450, source)))
    g = Group(status="documented", items=[_item(value, "P1-B001", source, **context)])
    if rule in {"POLARITY_MISMATCH", "FAMILY_SUBJECT_REQUIRED"}:
        assert _ground_group(doc, group, g, "local")["items"][0]["value"] == value
    else:
        with pytest.raises(SemanticValidationError) as exc:
            _ground_group(doc, group, g, "local")
        assert exc.value.rule_id == (rule or "REVIEW_DOSE_LINK")


def test_characterize_test_time_separate_table_cells():
    def draw(c):
        c.grid([20, 180, 370], [450, 410, 370])
        c.drawString(30, 425, "Ngày lấy mẫu")
        c.drawString(190, 425, "12/12/2026")

    doc = parse_pdf(pdf(draw))
    first, second = doc.pages[0].blocks
    assert first.table == second.table and first.table is not None
    item = _item(second.text, second.id, second.text)
    item["evidence"].insert(0, {"block_id": first.id, "quote": first.text})
    result = _ground_group(
        doc, "test_times", Group(status="documented", items=[item]), "local"
    )
    assert [e["source_text"] for e in result["items"][0]["evidence"]] == [
        first.text,
        second.text,
    ]
