"""JSON and PDF export renderer for immutable doctor-confirmed reports."""

import json
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError
from reportlab.platypus import Paragraph

from app.modules.consultations.schemas import ConfirmedDetail, ConsultationModel
from app.modules.reports.export import (
    ReportExportError,
    _document,
    _esc,
    _fmt_dt,
    _groups,
    _register_fonts,
    _styles,
)
from app.modules.reports.schemas import ExportFormat, MedicalFact


class ConfirmedReportExportProjection(ConsultationModel):
    """Canonical projection shared between JSON and PDF confirmed report exports."""

    facts: list[MedicalFact] = []
    doctorName: str | None = None
    groups: dict[str, str] = {}
    gaps: dict[str, str] = {}
    caseId: UUID
    detail: ConfirmedDetail
    generatorId: str | None = None
    generatorVersion: str | None = None
    sourceFingerprint: str | None = None


def _render_pdf_bytes(
    projection: ConfirmedReportExportProjection, font_dir: Path | None
) -> bytes:
    _register_fonts(font_dir)
    styles = _styles()
    detail = projection.detail
    summary = detail.summary
    source = summary.source

    title = "BÁO CÁO BÁC SĨ XÁC NHẬN"
    status = "ĐÃ XÁC NHẬN" if summary.isCurrent else "BẢN LỊCH SỬ"
    doctor = _esc(projection.doctorName or "Chưa có tên hiển thị")
    story = [
        Paragraph(title, styles["title"]),
        Paragraph(
            f"<b>Bác sĩ xác nhận</b>   {doctor}   ·   {_fmt_dt(summary.confirmedAt)}",
            styles["subtitle"],
        ),
    ]
    warnings: list[str] = []
    if not summary.isCurrent:
        warnings.append(
            "Đây là phiên bản xác nhận lịch sử, không phải bản hiện hành của ca."
        )
    if source.stale:
        warnings.append(
            "Nguồn dữ liệu (hồ sơ/ảnh X-quang) đã thay đổi so với bản AI gốc của phiên bản này."
        )
    if source.generatorChanged:
        warnings.append("Bộ tạo báo cáo đã thay đổi từ khi lập bản sơ bộ.")
    if not source.isCurrent:
        warnings.append("Bản AI tham chiếu không còn là bản AI hiện hành của ca.")

    for warning in warnings:
        story.append(Paragraph(_esc(warning), styles["warning"]))
    story.append(
        Paragraph(
            "Các mục không có dấu “Bác sĩ sửa” được giữ nguyên từ AI sơ bộ.",
            styles["muted"],
        )
    )
    rows = {}
    for stmt in detail.statements:
        group = projection.groups.get(stmt.statementId, "other")
        rows.setdefault(group, []).append(
            (stmt.text, stmt.origin == "DOCTOR_AUTHORED", "")
        )
    _groups(story, styles, rows, projection.gaps, projection.facts)
    if not rows:
        story.append(
            Paragraph("Không có nhận định trong bản xác nhận.", styles["muted"])
        )
    story.append(Paragraph("Ghi chú của bác sĩ", styles["group"]))
    if detail.content.notes:
        story.append(
            Paragraph(_esc(detail.content.notes).replace("\n", "<br/>"), styles["body"])
        )
    else:
        story.append(Paragraph("Không có ghi chú bổ sung.", styles["muted"]))
    removed = sum(edit.replacement is None for edit in detail.content.edits)
    if removed:
        story.append(
            Paragraph(
                f"Bác sĩ đã loại {removed} nhận định khỏi bản AI sơ bộ.",
                styles["muted"],
            )
        )
    return _document(
        story,
        title,
        summary.version,
        projection.caseId,
        f"{projection.caseId} / {summary.id} / {summary.confirmedBy} / {summary.aiReportId} / {detail.draftId}",
        status,
    )


class ConfirmedReportExportRenderer:
    """Pure renderer producing canonical UTF-8 JSON and A4 PDF for confirmed reports."""

    def __init__(self, *, font_dir: Path | None = None) -> None:
        self._font_dir = font_dir

    def render(
        self, projection: ConfirmedReportExportProjection, format: ExportFormat
    ) -> bytes:
        if not isinstance(projection, ConfirmedReportExportProjection):
            raise TypeError("Expected a ConfirmedReportExportProjection instance.")
        try:
            validated = ConfirmedReportExportProjection.model_validate(
                projection.model_dump()
            )
        except ValidationError:
            raise

        if format == "json":
            return json.dumps(
                validated.detail.model_dump(mode="json"),
                ensure_ascii=False,
                indent=2,
            ).encode("utf-8")

        if format == "pdf":
            try:
                return _render_pdf_bytes(validated, self._font_dir)
            except ReportExportError:
                raise
            except Exception as exc:  # pragma: no cover - defensive boundary
                raise ReportExportError("REPORT_EXPORT_FAILED") from exc

        raise ValueError(f"Unsupported export format: {format}")


DEFAULT_CONFIRMED_REPORT_RENDERER = ConfirmedReportExportRenderer()

__all__ = [
    "ConfirmedReportExportProjection",
    "ConfirmedReportExportRenderer",
    "DEFAULT_CONFIRMED_REPORT_RENDERER",
]
