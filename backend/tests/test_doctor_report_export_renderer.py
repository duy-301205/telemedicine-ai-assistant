"""Tests for immutable doctor-confirmed report JSON and PDF export rendering."""

import io
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from pypdf import PdfReader

from app.modules.consultations.export import (
    DEFAULT_CONFIRMED_REPORT_RENDERER,
    ConfirmedReportExportProjection,
    ConfirmedReportExportRenderer,
)
from app.modules.consultations.schemas import (
    ConfirmedDetail,
    ConfirmedSummary,
    DoctorContent,
    DoctorEdit,
    EffectiveStatement,
    SourceState,
)
from app.modules.reports.export import ReportExportError


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _sample_projection(
    *,
    version: int = 1,
    stale: bool = False,
    is_current: bool = True,
    generator_changed: bool = False,
    notes: str | None = (
        "Bệnh nhân ho kéo dài, cần đối chiếu phim X-quang ngực thẳng và tiền sử dị ứng thuốc cản quang."
    ),
    long_text: bool = False,
) -> ConfirmedReportExportProjection:
    case_id = UUID("11111111-1111-1111-1111-111111111111")
    ai_report_id = UUID("22222222-2222-2222-2222-222222222222")
    confirmed_id = UUID("33333333-3333-3333-3333-333333333333")
    doctor_id = UUID("44444444-4444-4444-4444-444444444444")
    draft_id = UUID("55555555-5555-5555-5555-555555555555")

    extra = (
        " "
        + " ".join(
            f"Chi tiết đối chiếu lâm sàng mục {i} với đầy đủ dấu tiếng Việt."
            for i in range(1, 55)
        )
        if long_text
        else ""
    )

    detail = ConfirmedDetail(
        summary=ConfirmedSummary(
            id=confirmed_id,
            version=version,
            aiReportId=ai_report_id,
            confirmedBy=doctor_id,
            confirmedAt=datetime(2026, 12, 7, 10, 30, 0, tzinfo=UTC),
            isCurrent=is_current,
            source=SourceState(
                aiReportId=ai_report_id,
                stale=stale,
                isCurrent=is_current,
                generatorChanged=generator_changed,
                canConfirm=not stale and is_current and not generator_changed,
            ),
        ),
        draftId=draft_id,
        draftRevision=2,
        content=DoctorContent(
            edits=[
                DoctorEdit(
                    statementId="stmt-2",
                    replacement=(
                        "Bác sĩ chỉnh sửa: Ghi nhận tràn dịch màng phổi mức độ ít bên phải, "
                        "cần theo dõi thêm trên hội chẩn." + extra
                    ),
                ),
                DoctorEdit(
                    statementId="stmt-3",
                    replacement=None,
                ),
            ],
            notes=notes,
        ),
        statements=[
            EffectiveStatement(
                statementId="stmt-1",
                text="Triệu chứng ho khan kéo dài 2 tuần, không sốt cao." + extra,
                origin="AI_GENERATED",
                evidenceIds=["ev-doc-1"],
            ),
            EffectiveStatement(
                statementId="stmt-2",
                text=(
                    "Bác sĩ chỉnh sửa: Ghi nhận tràn dịch màng phổi mức độ ít bên phải, "
                    "cần theo dõi thêm trên hội chẩn." + extra
                ),
                origin="DOCTOR_AUTHORED",
                evidenceIds=[],
            ),
        ],
        schemaVersion=1,
    )
    return ConfirmedReportExportProjection(
        caseId=case_id,
        detail=detail,
        generatorId="mock",
        generatorVersion="1",
        sourceFingerprint="abc123fingerprint",
    )


def test_json_export_matches_confirmed_detail_schema_and_unicode() -> None:
    projection = _sample_projection()
    raw = DEFAULT_CONFIRMED_REPORT_RENDERER.render(projection, "json")
    payload = json.loads(raw.decode("utf-8"))

    validated = ConfirmedDetail.model_validate(payload)
    assert validated == projection.detail
    assert validated.statements[0].origin == "AI_GENERATED"
    assert validated.statements[0].evidenceIds == ["ev-doc-1"]
    assert validated.statements[1].origin == "DOCTOR_AUTHORED"
    assert validated.statements[1].evidenceIds == []
    assert validated.content.edits[1].replacement is None


def test_pdf_export_renders_vietnamese_provenance_and_distinguishes_ai_vs_doctor() -> (
    None
):
    projection = _sample_projection().model_copy(
        update={
            "doctorName": "Nguyễn Văn A",
            "groups": {"stmt-1": "symptoms", "stmt-2": "xray"},
        }
    )
    pdf_bytes = DEFAULT_CONFIRMED_REPORT_RENDERER.render(projection, "pdf")
    assert pdf_bytes.startswith(b"%PDF-")

    text = _extract_pdf_text(pdf_bytes)
    assert "BÁO CÁO BÁC SĨ XÁC NHẬN" in text
    assert "AI_GENERATED" in text or "AI sơ bộ" in text
    assert "DOCTOR_AUTHORED" in text or "Bác sĩ xác nhận" in text
    assert "Triệu chứng ho khan kéo dài 2 tuần" in text
    assert "Bác sĩ chỉnh sửa: Ghi nhận tràn dịch màng phổi mức độ ít bên phải" in text
    assert "ev-doc-1" not in text and "stmt-" not in text
    assert "Nguyễn Văn A" in text and "1. Triệu chứng" in text
    assert "2. X-quang" in text and "Bác sĩ sửa" in text
    assert "AI_GENERATED" not in text and "DOCTOR_AUTHORED" not in text
    subject = PdfReader(io.BytesIO(pdf_bytes)).metadata.subject
    for key in (projection.detail.summary.id, projection.detail.summary.confirmedBy):
        assert str(key) not in text and str(key) in subject
    assert "Không phải chẩn đoán xác định" in text


def test_pdf_and_json_share_canonical_projection_fields() -> None:
    projection = _sample_projection(
        version=3, stale=True, is_current=False, generator_changed=True
    )
    json_payload = ConfirmedDetail.model_validate(
        json.loads(
            DEFAULT_CONFIRMED_REPORT_RENDERER.render(projection, "json").decode("utf-8")
        )
    )
    pdf_text = _extract_pdf_text(
        DEFAULT_CONFIRMED_REPORT_RENDERER.render(projection, "pdf")
    )

    assert f"v{json_payload.summary.version}" in pdf_text
    assert "BẢN LỊCH SỬ" in pdf_text
    assert str(json_payload.summary.aiReportId) not in pdf_text
    assert str(json_payload.draftId) not in pdf_text
    assert json_payload == projection.detail
    assert "stale" in pdf_text.lower() or "thay đổi" in pdf_text.lower()
    for stmt in json_payload.statements:
        assert stmt.statementId not in pdf_text
        assert " ".join(stmt.text.split()) in " ".join(pdf_text.split())


def test_pdf_export_handles_long_content_pagination_and_empty_notes() -> None:
    projection = _sample_projection(notes=None, long_text=True)
    pdf_bytes = DEFAULT_CONFIRMED_REPORT_RENDERER.render(projection, "pdf")
    reader = PdfReader(io.BytesIO(pdf_bytes))
    assert len(reader.pages) >= 2
    text = _extract_pdf_text(pdf_bytes)
    assert "Chưa có dữ liệu" in text or "Không có ghi chú bổ sung" in text
    assert "mục 54" in text


def test_pdf_export_escapes_markup_urls_and_paths_as_plain_text() -> None:
    projection = _sample_projection(
        notes='Xem <script>alert("x")</script> & https://example.com/a?b=1&c=2 hoặc C:\\Windows\\System32'
    )
    pdf_bytes = DEFAULT_CONFIRMED_REPORT_RENDERER.render(projection, "pdf")
    text = _extract_pdf_text(pdf_bytes)
    assert '<script>alert("x")</script>' in text
    assert "https://example.com/a?b=1&c=2" in text


def test_renderer_rejects_missing_font_dir_with_safe_error(tmp_path: Path) -> None:
    renderer = ConfirmedReportExportRenderer(font_dir=tmp_path)
    projection = _sample_projection()
    with pytest.raises(ReportExportError, match="REPORT_EXPORT_FAILED"):
        renderer.render(projection, "pdf")
    with pytest.raises(ValueError, match="Unsupported export format"):
        renderer.render(projection, "xml")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        renderer.render({"not": "projection"}, "json")  # type: ignore[arg-type]
    assert uuid4() != projection.caseId
