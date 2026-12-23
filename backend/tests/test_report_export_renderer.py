import json
from copy import deepcopy
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from pypdf import PdfReader

from app.modules.reports.schemas import (
    ChecklistItem,
    Citation,
    Evidence,
    ExportProjection,
    Gap,
    Generator,
    NormalizedBox,
    ReportDocument,
    ReportRenderer,
    ReportStatement,
    Roi,
    SourceProvenance,
    XrayEvidence,
)

NOW = datetime(2026, 12, 7, 11, 30, tzinfo=UTC)


def _make_projection(
    *,
    num_extra_statements: int = 0,
    xray_state: str = "valid",
    medical_state: str = "valid",
    evidence_availability: str = "available",
) -> ReportDocument:
    case_id = uuid4()
    report_id = uuid4()
    doc_id = uuid4()
    img_id = uuid4()
    att_id = uuid4()

    statements: list[ReportStatement] = []
    evidence: list[Evidence] = []
    gaps: list[Gap] = []

    if medical_state == "valid":
        groups = [
            ("symptoms", "Triệu chứng: Ho khan kéo dài, khó thở nhẹ khi gắng sức."),
            ("medical_history", "Tiền sử: Tăng huyết áp điều trị ngoại trú."),
            ("medications", "Thuốc: Amlodipine 5mg uống sáng."),
            (
                "allergies",
                "Dị ứng: Chưa ghi nhận dị ứng thuốc trong hồ sơ & <script>alert(1)</script>.",
            ),
            ("lab_test_times", "Thời điểm xét nghiệm: Công thức máu 08:15 06/12/2026."),
        ]
        for idx, (group, text) in enumerate(groups, start=1):
            ev_id = f"ev-med-{idx}"
            evidence.append(
                Evidence(
                    id=ev_id,
                    kind="citation",
                    availability=evidence_availability,
                    citation=Citation(
                        documentId=doc_id,
                        page=1 if idx <= 3 else 2,
                        sourceText=f"Trích đoạn tiếng Việt có dấu {idx}: Đặng Văn A & <b>bold</b> https://example.test/file.pdf C:\\secret\\path.txt",
                        rect=NormalizedBox(left=0.1, top=0.1, right=0.6, bottom=0.25),
                    ),
                    xray=None,
                )
            )
            statements.append(
                ReportStatement(
                    id=f"stmt-med-{idx}",
                    group=group,
                    text=text,
                    evidenceIds=[ev_id],
                )
            )
        for extra_idx in range(num_extra_statements):
            ev_id = f"ev-extra-{extra_idx + 1}"
            long_token = "X" * 110
            evidence.append(
                Evidence(
                    id=ev_id,
                    kind="citation",
                    availability=evidence_availability,
                    citation=Citation(
                        documentId=doc_id,
                        page=2,
                        sourceText=f"Bằng chứng mở rộng số {extra_idx + 1}: Đọc kỹ nội dung tiếng Việt dài {long_token}",
                        rect=NormalizedBox(left=0.05, top=0.2, right=0.9, bottom=0.4),
                    ),
                    xray=None,
                )
            )
            statements.append(
                ReportStatement(
                    id=f"stmt-extra-{extra_idx + 1}",
                    group="symptoms",
                    text=(
                        f"Nhận định bổ sung {extra_idx + 1}: Bệnh nhân có biểu hiện lâm sàng "
                        f"cần bác sĩ đối chiếu lại trên tài liệu gốc ({long_token})."
                    ),
                    evidenceIds=[ev_id],
                )
            )
    else:
        for group in (
            "symptoms",
            "medical_history",
            "medications",
            "allergies",
            "lab_test_times",
        ):
            gaps.append(Gap(group=group, reason=medical_state))

    if xray_state == "valid":
        for idx, (label, score, rois) in enumerate(
            [
                (
                    "Cardiomegaly",
                    0.8125,
                    [Roi(id="roi-1", x=0.2, y=0.25, width=0.35, height=0.3)],
                ),
                ("Pleural Effusion", 0.25, []),
                (
                    "Lung Opacity",
                    0.5,
                    [Roi(id="roi-2", x=0.4, y=0.15, width=0.2, height=0.25)],
                ),
            ],
            start=1,
        ):
            ev_id = f"ev-xray-{idx}"
            evidence.append(
                Evidence(
                    id=ev_id,
                    kind="xray",
                    availability=evidence_availability,
                    citation=None,
                    xray=XrayEvidence(
                        imageId=img_id,
                        attemptId=att_id,
                        label=label,
                        score=score,
                        rois=rois,
                    ),
                )
            )
            statements.append(
                ReportStatement(
                    id=f"stmt-xray-{idx}",
                    group="xray",
                    text=f"Mock AI X-quang — {label}: điểm dự đoán {score} (chưa xác minh).",
                    evidenceIds=[ev_id],
                )
            )
    else:
        gaps.append(Gap(group="xray", reason=xray_state))

    return ReportDocument(
        id=report_id,
        caseId=case_id,
        version=3,
        schemaVersion=1,
        createdAt=NOW,
        status="preliminary_mock",
        generator=Generator(id="mock", version="1"),
        warning=(
            "Báo cáo sơ bộ do Mock AI tổng hợp để hỗ trợ chuẩn bị hội chẩn; "
            "không phải chẩn đoán xác định và không đưa ra chỉ định điều trị."
        ),
        provenance=[
            SourceProvenance(
                kind="medical_record",
                state=medical_state,
                resourceId=doc_id if medical_state != "missing" else None,
                attemptId=None,
                resultUpdatedAt=NOW if medical_state == "valid" else None,
                providerId="mock" if medical_state != "missing" else None,
                providerVersion=None,
            ),
            SourceProvenance(
                kind="xray",
                state=xray_state,
                resourceId=img_id if xray_state != "missing" else None,
                attemptId=att_id
                if xray_state not in ("missing", "not_processed")
                else None,
                resultUpdatedAt=NOW if xray_state == "valid" else None,
                providerId="mock" if xray_state != "missing" else None,
                providerVersion="1" if xray_state != "missing" else None,
            ),
        ],
        statements=statements,
        gaps=gaps,
        checklist=[
            ChecklistItem(
                id="chk-1",
                text="Đối chiếu trực tiếp tài liệu PDF & ảnh X-quang gốc trước hội chẩn.",
                reason="unverified",
            )
        ],
        evidence=evidence,
    )


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    reader = PdfReader(BytesIO(pdf_bytes))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def test_renderer_protocol_and_json_pdf_consistency():
    from app.modules.reports.export import ReportExportRenderer

    renderer = ReportExportRenderer()
    typed_renderer: ReportRenderer = renderer
    assert callable(typed_renderer.render)

    projection: ExportProjection = _make_projection(num_extra_statements=2)
    snapshot_before = deepcopy(projection.model_dump())

    json_bytes = typed_renderer.render(projection, "json")
    pdf_bytes = typed_renderer.render(projection, "pdf")

    # Input projection must never be mutated.
    assert projection.model_dump() == snapshot_before

    # JSON round-trip matches ExportProjection exactly and preserves Vietnamese UTF-8.
    parsed_json = json.loads(json_bytes.decode("utf-8"))
    assert ReportDocument.model_validate(parsed_json) == projection
    assert "Báo cáo sơ bộ" in json_bytes.decode("utf-8")

    # PDF text matches key fields from the same ExportProjection.
    pdf_text = _extract_pdf_text(pdf_bytes)
    assert str(projection.id) not in pdf_text
    assert str(projection.id) in PdfReader(BytesIO(pdf_bytes)).metadata.subject
    assert str(projection.caseId) not in pdf_text
    assert str(projection.caseId)[:8].upper() in pdf_text
    assert f"v{projection.version}" in pdf_text
    assert "Mock AI" in pdf_text and "Chưa được bác sĩ xác nhận" in pdf_text
    assert "Cardiomegaly" in pdf_text
    assert "0.8125" in pdf_text
    assert "Pleural Effusion" in pdf_text
    assert "Lung Opacity" in pdf_text
    for stmt in projection.statements:
        assert stmt.id not in pdf_text
        assert stmt.id in json_bytes.decode()
    for item in projection.checklist:
        assert item.text in pdf_text
    for ev in projection.evidence:
        assert ev.id not in pdf_text
        assert ev.id in json_bytes.decode()


def test_multipage_vietnamese_font_embedding_markup_escape_and_urls_as_text():
    from app.modules.reports.export import ReportExportRenderer

    renderer = ReportExportRenderer()
    projection = _make_projection(num_extra_statements=18)
    pdf_bytes = renderer.render(projection, "pdf")

    reader = PdfReader(BytesIO(pdf_bytes))
    assert len(reader.pages) >= 2

    # Check both Regular and Bold NotoSans fonts are embedded on pages.
    first_page_fonts = reader.pages[0]["/Resources"]["/Font"]
    embedded_font_names = set()
    for font_ref in first_page_fonts.values():
        font_obj = font_ref.get_object()
        base_font = str(font_obj.get("/BaseFont", ""))
        if "NotoSans" in base_font:
            descriptor = font_obj["/FontDescriptor"].get_object()
            assert "/FontFile2" in descriptor
            embedded_font_names.add(base_font)
    assert any("NotoSans-Regular" in name for name in embedded_font_names)
    assert any("NotoSans-Bold" in name for name in embedded_font_names)

    full_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    # Vietnamese diacritics & markup-like strings must appear literally as text.
    assert "Đặng Văn A" in full_text
    assert "<script>alert(1)</script>" in full_text
    assert "<b>bold</b>" in full_text
    assert "https://example.test/file.pdf" in full_text
    assert "C:\\secret\\path.txt" in full_text
    # Page numbers should be present on pages.
    assert "Trang 1" in full_text
    assert "Trang 2" in full_text


@pytest.mark.parametrize(
    "medical_state,xray_state,availability",
    [
        ("valid", "no_fixture", "available"),
        ("failed", "valid", "unavailable"),
        ("missing", "valid", "available"),
    ],
)
def test_partial_sources_gaps_and_unavailable_evidence(
    medical_state: str, xray_state: str, availability: str
):
    from app.modules.reports.export import ReportExportRenderer

    renderer = ReportExportRenderer()
    projection = _make_projection(
        medical_state=medical_state,
        xray_state=xray_state,
        evidence_availability=availability,
    )
    json_bytes = renderer.render(projection, "json")
    pdf_bytes = renderer.render(projection, "pdf")

    assert ReportDocument.model_validate_json(json_bytes) == projection
    pdf_text = _extract_pdf_text(pdf_bytes)
    assert str(projection.id) not in pdf_text
    assert str(projection.id) in PdfReader(BytesIO(pdf_bytes)).metadata.subject
    for gap in projection.gaps:
        assert {
            "failed": "Xử lý lỗi",
            "missing": "Chưa tải lên",
            "no_fixture": "Chưa có dữ liệu mô phỏng",
        }[gap.reason] in pdf_text
    for ev in projection.evidence:
        assert (
            "Khả dụng" if ev.availability == "available" else "Không khả dụng"
        ) in pdf_text


def test_unsupported_format_invalid_projection_and_missing_font_failure(tmp_path: Path):
    from app.modules.reports.export import ReportExportError, ReportExportRenderer

    renderer = ReportExportRenderer()
    projection = _make_projection()

    with pytest.raises(ValueError, match="Unsupported export format"):
        renderer.render(projection, "html")  # type: ignore[arg-type]

    with pytest.raises((TypeError, ValidationError)):
        renderer.render(None, "json")  # type: ignore[arg-type]

    # Missing bundled font directory must raise ReportExportError safely.
    broken_renderer = ReportExportRenderer(font_dir=tmp_path)
    with pytest.raises(ReportExportError, match="REPORT_EXPORT_FAILED"):
        broken_renderer.render(projection, "pdf")


def test_printable_tables_preserve_free_text_and_scope_events_to_source():
    from app.modules.extraction.provider import _format_display_value
    from app.modules.reports.export import (
        PrintableReport,
        ReportExportRenderer,
        _table_rows,
    )
    from app.modules.reports.schemas import MedicalFact

    report = _make_projection()
    citation = next(ev.citation for ev in report.evidence if ev.citation)

    def fact(group, name, **attrs):
        meta = {"assertion": "present", "warning_codes": [], **attrs}
        return MedicalFact(
            group=group,
            metadata=meta,
            citation=citation.model_copy(update={"sourceText": name}),
            value=_format_display_value({"value": name, **meta}, group),
        )

    med = fact("medications", "Thuốc A", dose="1 viên", route="uống")
    items = [
        ("Thuốc: " + med.value, False, ""),
        ("Thuốc không rõ tên", False, ""),
        ("Đã sửa", True, ""),
    ]
    rows, notes = _table_rows("medications", items, [med], "Thuốc")
    assert len(rows) == 1 and rows[0]["Thuốc"] == "Thuốc A"
    assert notes == items[1:]
    labs = [
        fact("lab_test_times", "Hóa sinh", test_name="Hóa sinh", event=e, time=t)
        for e, t in [("order", "23:55"), ("collection", "00:05"), ("result", "01:20")]
    ]
    items = [(f.value, False, "") for f in labs]
    rows, notes = _table_rows("lab_test_times", items, labs, "Thời điểm xét nghiệm")
    assert not notes and len(rows) == 1
    assert rows[0]["Chỉ định"] == "23:55" and rows[0]["Trả kết quả"] == "01:20"
    labs[2].citation = labs[2].citation.model_copy(update={"page": 99})
    assert (
        len(_table_rows("lab_test_times", items, labs, "Thời điểm xét nghiệm")[0]) == 2
    )
    stmt = next(s for s in report.statements if s.group == "medications")
    stmt.text = "Thuốc: " + med.value
    from app.modules.reports.export import clinical_rows
    from app.modules.reports.schemas import ReportStatement

    lab_statements = [
        ReportStatement(
            id=str(i), group=fact.group, text=fact.value, evidenceIds=["example"]
        )
        for i, fact in enumerate(labs)
    ]
    linked = clinical_rows([stmt, *lab_statements], [med, *labs])
    assert [row.statementIds for row in linked] == [[stmt.id], ["0", "1"], ["2"]]
    assert linked[0].cells["Liều"] == "1 viên"
    assert "Trả kết quả" not in linked[1].cells
    printable = PrintableReport(**report.model_dump(), facts=[med])
    renderer = ReportExportRenderer()
    assert renderer.render(report, "json") == renderer.render(printable, "json")
    text = _extract_pdf_text(renderer.render(printable, "pdf"))
    assert "Liều" in text and "1 viên" in text and "Cách dùng" in text
    assert "Thuốc A" in text and "Trạng thái" not in text
