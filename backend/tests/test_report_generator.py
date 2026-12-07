from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.reports.schemas import (
    Citation,
    Generator,
    MedicalFact,
    MedicalGroup,
    MedicalSourceSnapshot,
    NormalizedBox,
    ReportContent,
    ReportGenerator,
    Roi,
    SourceProvenance,
    SourceSnapshot,
    SourceState,
    XrayEvidence,
    XraySourceSnapshot,
)

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
MEDICAL_GROUPS: tuple[MedicalGroup, ...] = (
    "symptoms",
    "medical_history",
    "medications",
    "allergies",
    "lab_test_times",
)
XRAY_LABELS = ("Cardiomegaly", "Pleural Effusion", "Lung Opacity")


def _make_citation(document_id, page: int, text: str, offset: float = 0.1) -> Citation:
    return Citation(
        documentId=document_id,
        page=page,
        sourceText=text,
        rect=NormalizedBox(
            left=offset,
            top=offset,
            right=min(offset + 0.3, 1.0),
            bottom=min(offset + 0.2, 1.0),
        ),
    )


def _make_medical_snapshot(
    state: SourceState,
    *,
    facts: list[MedicalFact] | None = None,
    document_id=None,
) -> MedicalSourceSnapshot:
    if state == "missing":
        return MedicalSourceSnapshot(
            provenance=SourceProvenance(
                kind="medical_record",
                state="missing",
                resourceId=None,
                attemptId=None,
                resultUpdatedAt=None,
                providerId=None,
                providerVersion=None,
            ),
            documentDigest=None,
            facts=[],
        )
    doc_id = document_id or uuid4()
    return MedicalSourceSnapshot(
        provenance=SourceProvenance(
            kind="medical_record",
            state=state,
            resourceId=doc_id,
            attemptId=None,
            resultUpdatedAt=NOW if state == "valid" else None,
            providerId="mock" if state != "not_processed" else None,
            providerVersion=None,
        ),
        documentDigest="a" * 64,
        facts=facts or [],
    )


def _make_xray_snapshot(
    state: SourceState,
    *,
    with_rois: bool = True,
    image_id=None,
    attempt_id=None,
) -> XraySourceSnapshot:
    if state == "missing":
        return XraySourceSnapshot(
            provenance=SourceProvenance(
                kind="xray",
                state="missing",
                resourceId=None,
                attemptId=None,
                resultUpdatedAt=None,
                providerId=None,
                providerVersion=None,
            ),
            imageDigest=None,
            startedAt=None,
            predictions=[],
        )
    img_id = image_id or uuid4()
    att_id = None if state == "not_processed" else (attempt_id or uuid4())
    predictions: list[XrayEvidence] = []
    if state == "valid":
        scores = (0.8125, 0.25, 0.5)
        for idx, (label, score) in enumerate(zip(XRAY_LABELS, scores, strict=True)):
            rois = (
                [
                    Roi(
                        id=f"roi-{idx + 1}",
                        x=0.1 * (idx + 1),
                        y=0.2,
                        width=0.25,
                        height=0.3,
                    )
                ]
                if with_rois and idx in (0, 2)
                else []
            )
            predictions.append(
                XrayEvidence(
                    imageId=img_id,
                    attemptId=att_id,
                    label=label,
                    score=score,
                    rois=rois,
                )
            )
    return XraySourceSnapshot(
        provenance=SourceProvenance(
            kind="xray",
            state=state,
            resourceId=img_id,
            attemptId=att_id,
            resultUpdatedAt=NOW if state == "valid" else None,
            providerId="mock" if state != "not_processed" else None,
            providerVersion="1" if state != "not_processed" else None,
        ),
        imageDigest="b" * 64,
        startedAt=NOW if state != "not_processed" else None,
        predictions=predictions,
    )


def _all_five_medical_facts(document_id) -> list[MedicalFact]:
    samples = (
        ("symptoms", "Ho khan kéo dài 5 ngày", 1, "Bệnh nhân ho khan 5 ngày"),
        ("medical_history", "Tăng huyết áp", 1, "Tiền sử: tăng huyết áp"),
        ("medications", "Amlodipine 5mg/ngày", 1, "Đang dùng Amlodipine 5mg"),
        ("allergies", "Dị ứng penicillin", 2, "Ghi nhận dị ứng penicillin"),
        (
            "lab_test_times",
            "Xét nghiệm máu 08:30 05/12/2026",
            2,
            "XN máu 08:30 05/12/2026",
        ),
    )
    return [
        MedicalFact(
            group=group,
            value=value,
            citation=_make_citation(
                document_id, page, source_text, offset=0.1 + i * 0.05
            ),
        )
        for i, (group, value, page, source_text) in enumerate(samples)
    ]


def test_generator_identity_protocol_and_determinism():
    from app.modules.reports.generator import RuleBasedReportGenerator

    generator = RuleBasedReportGenerator()
    typed_generator: ReportGenerator = generator
    assert hasattr(typed_generator, "identity") and callable(typed_generator.generate)
    assert typed_generator.identity == Generator(id="mock", version="1")

    doc_id = uuid4()
    snapshot = SourceSnapshot(
        caseId=uuid4(),
        schemaVersion=1,
        medicalRecord=_make_medical_snapshot(
            "valid", document_id=doc_id, facts=_all_five_medical_facts(doc_id)
        ),
        xray=_make_xray_snapshot("valid"),
    )
    first = generator.generate(snapshot)
    second = generator.generate(snapshot)
    assert isinstance(first, ReportContent)
    assert first == second
    assert first.model_dump_json() == second.model_dump_json()


def test_generates_from_both_valid_sources_with_exact_grounding():
    from app.modules.reports.generator import RuleBasedReportGenerator

    generator = RuleBasedReportGenerator()
    case_id = uuid4()
    doc_id = uuid4()
    img_id = uuid4()
    att_id = uuid4()
    facts = _all_five_medical_facts(doc_id)
    medical = _make_medical_snapshot("valid", document_id=doc_id, facts=facts)
    xray = _make_xray_snapshot(
        "valid", with_rois=True, image_id=img_id, attempt_id=att_id
    )
    snapshot = SourceSnapshot(
        caseId=case_id,
        schemaVersion=1,
        medicalRecord=medical,
        xray=xray,
    )

    content = ReportContent.model_validate(generator.generate(snapshot).model_dump())
    evidence_by_id = {item.id: item for item in content.evidence}

    # All 5 medical groups and xray are represented in statements, with 0 gaps.
    assert content.gaps == []
    statement_groups = {stmt.group for stmt in content.statements}
    assert statement_groups == set(MEDICAL_GROUPS) | {"xray"}

    # Every statement references real evidence from the snapshot.
    for stmt in content.statements:
        assert len(stmt.evidenceIds) >= 1
        for ev_id in stmt.evidenceIds:
            ev = evidence_by_id[ev_id]
            if stmt.group == "xray":
                assert ev.kind == "xray"
                assert ev.xray is not None
                assert ev.xray.imageId == img_id
                assert ev.xray.attemptId == att_id
            else:
                assert ev.kind == "citation"
                assert ev.citation is not None
                assert ev.citation.documentId == doc_id

    # Verify all 3 X-ray labels, exact scores, and exact ROIs are preserved.
    xray_evidence = [
        ev.xray for ev in content.evidence if ev.kind == "xray" and ev.xray
    ]
    assert [(ev.label, ev.score) for ev in xray_evidence] == [
        ("Cardiomegaly", 0.8125),
        ("Pleural Effusion", 0.25),
        ("Lung Opacity", 0.5),
    ]
    assert xray_evidence[0].rois == xray.predictions[0].rois
    assert xray_evidence[1].rois == []
    assert xray_evidence[2].rois == xray.predictions[2].rois

    # Checklist must still require doctor verification even when both Mock AI sources succeed.
    assert any(item.reason == "unverified" for item in content.checklist)

    # Disclaimer and research safety checks.
    combined_text = " ".join(
        [
            content.warning,
            *(s.text for s in content.statements),
            *(c.text for c in content.checklist),
        ]
    ).lower()
    assert "sơ bộ" in content.warning.lower()
    assert "mock ai" in content.warning.lower()
    for forbidden in (
        "chẩn đoán xác định",
        "kê đơn",
        "phác đồ điều trị",
        "đã được bác sĩ xác minh",
        "mt1",
        "mt2",
        "mt3",
    ):
        if forbidden == "chẩn đoán xác định":
            # Allowed only in negative disclaimer ("không phải chẩn đoán xác định"), not as a claim.
            assert "không phải chẩn đoán xác định" in content.warning.lower()
            for s in content.statements:
                assert forbidden not in s.text.lower()
        else:
            assert forbidden not in combined_text


@pytest.mark.parametrize(
    "xray_state",
    ["missing", "not_processed", "in_progress", "no_fixture", "failed"],
)
def test_medical_only_records_xray_gap_and_no_fake_predictions(xray_state: SourceState):
    from app.modules.reports.generator import RuleBasedReportGenerator

    generator = RuleBasedReportGenerator()
    doc_id = uuid4()
    snapshot = SourceSnapshot(
        caseId=uuid4(),
        schemaVersion=1,
        medicalRecord=_make_medical_snapshot(
            "valid", document_id=doc_id, facts=_all_five_medical_facts(doc_id)
        ),
        xray=_make_xray_snapshot(xray_state),
    )

    content = generator.generate(snapshot)
    assert all(stmt.group != "xray" for stmt in content.statements)
    assert all(ev.kind == "citation" for ev in content.evidence)
    assert any(g.group == "xray" and g.reason == xray_state for g in content.gaps)
    assert any(c.reason == xray_state for c in content.checklist)
    assert any(c.reason == "unverified" for c in content.checklist)


@pytest.mark.parametrize(
    "medical_state",
    ["missing", "not_processed", "in_progress", "no_fixture", "failed"],
)
def test_xray_only_records_medical_gaps_and_no_fake_citations(
    medical_state: SourceState,
):
    from app.modules.reports.generator import RuleBasedReportGenerator

    generator = RuleBasedReportGenerator()
    snapshot = SourceSnapshot(
        caseId=uuid4(),
        schemaVersion=1,
        medicalRecord=_make_medical_snapshot(medical_state),
        xray=_make_xray_snapshot("valid", with_rois=False),
    )

    content = generator.generate(snapshot)
    assert all(stmt.group == "xray" for stmt in content.statements)
    assert len(content.statements) == 3
    assert all(ev.kind == "xray" for ev in content.evidence)
    assert all(ev.xray is not None and ev.xray.rois == [] for ev in content.evidence)
    gap_map = {g.group: g.reason for g in content.gaps}
    assert gap_map == {group: medical_state for group in MEDICAL_GROUPS}
    assert any(c.reason == medical_state for c in content.checklist)
    assert any(c.reason == "unverified" for c in content.checklist)


@pytest.mark.parametrize(
    "medical_state,xray_state",
    [
        ("missing", "missing"),
        ("not_processed", "in_progress"),
        ("no_fixture", "failed"),
        ("failed", "no_fixture"),
    ],
)
def test_rejects_snapshot_with_no_valid_sources(
    medical_state: SourceState, xray_state: SourceState
):
    from app.modules.reports.generator import (
        NoValidSourceError,
        RuleBasedReportGenerator,
    )

    generator = RuleBasedReportGenerator()
    snapshot = SourceSnapshot(
        caseId=uuid4(),
        schemaVersion=1,
        medicalRecord=_make_medical_snapshot(medical_state),
        xray=_make_xray_snapshot(xray_state),
    )

    with pytest.raises(NoValidSourceError):
        generator.generate(snapshot)


def test_missing_groups_and_uncited_facts_do_not_produce_negation_or_ungrounded_claims():
    from app.modules.reports.generator import RuleBasedReportGenerator

    generator = RuleBasedReportGenerator()
    doc_id = uuid4()
    facts = [
        MedicalFact(
            group="symptoms",
            value="Đau ngực nhẹ",
            citation=_make_citation(doc_id, 1, "Đau ngực nhẹ"),
        ),
        # Un-cited fact in medical_history: must be dropped from statements/evidence.
        MedicalFact(
            group="medical_history",
            value="Đái tháo đường type 2",
            citation=None,
        ),
        # allergies, medications, lab_test_times have no facts at all.
    ]
    snapshot = SourceSnapshot(
        caseId=uuid4(),
        schemaVersion=1,
        medicalRecord=_make_medical_snapshot("valid", document_id=doc_id, facts=facts),
        xray=_make_xray_snapshot("missing"),
    )

    content = generator.generate(snapshot)

    # Only symptoms should produce a statement; medical_history has no citation so must be dropped.
    assert [s.group for s in content.statements] == ["symptoms"]
    assert len(content.evidence) == 1
    assert content.evidence[0].citation is not None
    assert content.evidence[0].citation.sourceText == "Đau ngực nhẹ"

    gap_map = {g.group: g.reason for g in content.gaps}
    assert gap_map == {
        "medical_history": "unverified",
        "medications": "not_in_source",
        "allergies": "not_in_source",
        "lab_test_times": "not_in_source",
        "xray": "missing",
    }

    # Must not turn missing allergies into clinical negation.
    all_text = " ".join(
        [*(s.text for s in content.statements), *(c.text for c in content.checklist)]
    ).lower()
    assert "không có dị ứng" not in all_text
    assert "không dị ứng" not in all_text
    assert any(c.reason == "unverified" for c in content.checklist)
    assert any(c.reason == "not_in_source" for c in content.checklist)


def test_rejects_invalid_snapshots():
    from app.modules.reports.generator import RuleBasedReportGenerator

    generator = RuleBasedReportGenerator()

    with pytest.raises((TypeError, ValueError, ValidationError)):
        generator.generate(None)  # type: ignore[arg-type]

    with pytest.raises((TypeError, ValueError, ValidationError)):
        generator.generate({"caseId": str(uuid4())})  # type: ignore[arg-type]

    # Unsupported schemaVersion
    bad_version = SourceSnapshot.model_construct(
        caseId=uuid4(),
        schemaVersion=99,
        medicalRecord=_make_medical_snapshot("missing"),
        xray=_make_xray_snapshot("valid"),
    )
    with pytest.raises(ValueError):
        generator.generate(bad_version)
