"""JSON and PDF export renderer for immutable doctor-confirmed reports."""

import json
from io import BytesIO
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.modules.consultations.schemas import ConfirmedDetail, ConsultationModel
from app.modules.reports.export import (
    _FONT_BOLD,
    _FONT_REGULAR,
    ReportExportError,
    _esc,
    _fmt_dt,
    _register_fonts,
    _styles,
)
from app.modules.reports.schemas import ExportFormat


class ConfirmedReportExportProjection(ConsultationModel):
    """Canonical projection shared between JSON and PDF confirmed report exports."""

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

    buffer = BytesIO()
    margin = 18 * mm
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=22 * mm,
        bottomMargin=20 * mm,
        title=f"Bao cao bac si xac nhan v{summary.version}",
        author="Telemedicine AI Prototype",
    )
    frame_width = A4[0] - 2 * margin

    def _draw_chrome(canvas, _doc) -> None:
        canvas.saveState()
        page_w, page_h = A4
        canvas.setFont(_FONT_BOLD, 8)
        canvas.setFillColor(colors.HexColor("#475569"))
        canvas.drawString(margin, page_h - 12 * mm, "BÁO CÁO BÁC SĨ XÁC NHẬN")
        canvas.setFont(_FONT_REGULAR, 8)
        canvas.drawRightString(
            page_w - margin,
            page_h - 12 * mm,
            f"v{summary.version} · {summary.id}",
        )
        canvas.setStrokeColor(colors.HexColor("#CBD5E1"))
        canvas.line(margin, page_h - 14.5 * mm, page_w - margin, page_h - 14.5 * mm)

        canvas.line(margin, 14 * mm, page_w - margin, 14 * mm)
        canvas.setFont(_FONT_REGULAR, 8)
        canvas.drawString(
            margin,
            9.5 * mm,
            "Tài liệu hỗ trợ chuẩn bị hội chẩn — Không phải chẩn đoán xác định hoặc chỉ định điều trị",
        )
        canvas.drawRightString(
            page_w - margin, 9.5 * mm, f"Trang {canvas.getPageNumber()}"
        )
        canvas.restoreState()

    current_label = (
        "Bản xác nhận hiện hành"
        if summary.isCurrent
        else "Bản xác nhận lịch sử (không phải bản hiện hành)"
    )
    story = [
        Paragraph("BÁO CÁO BÁC SĨ XÁC NHẬN", styles["title"]),
        Paragraph(
            f"Trạng thái: {_esc(current_label)} — Phiên bản bác sĩ xác nhận tách biệt với bản AI sơ bộ.",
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
            "Nguồn dữ liệu (hồ sơ/ảnh X-quang) đã thay đổi hoặc stale so với bản AI gốc của phiên bản này."
        )
    if source.generatorChanged:
        warnings.append(
            "Phiên bản AI generator hiện tại đã thay đổi so với lúc tạo bản AI nguồn."
        )
    if not source.isCurrent:
        warnings.append("Bản AI tham chiếu không còn là bản AI hiện hành của ca.")

    if warnings:
        warning_table = Table(
            [
                [
                    Paragraph(
                        "<b>Cảnh báo nguồn & lịch sử:</b> "
                        + " ".join(_esc(item) for item in warnings),
                        styles["warning"],
                    )
                ]
            ],
            colWidths=[frame_width],
        )
        warning_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FEF3C7")),
                    ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#F59E0B")),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.extend([warning_table, Spacer(1, 6)])

    story.append(
        Paragraph("I. Thông tin định danh, phiên bản & xác nhận", styles["section"])
    )
    generator_label = (
        f"{_esc(projection.generatorId)} v{_esc(projection.generatorVersion)}"
        if projection.generatorId and projection.generatorVersion
        else "Không ghi nhận"
    )
    meta_rows = [
        [
            Paragraph("Confirmed ID", styles["cell_bold"]),
            Paragraph(_esc(summary.id), styles["cell"]),
            Paragraph("Version", styles["cell_bold"]),
            Paragraph(
                f"v{summary.version} (schema v{detail.schemaVersion})",
                styles["cell"],
            ),
        ],
        [
            Paragraph("Case ID", styles["cell_bold"]),
            Paragraph(_esc(projection.caseId), styles["cell"]),
            Paragraph("Confirmed At (UTC)", styles["cell_bold"]),
            Paragraph(_esc(_fmt_dt(summary.confirmedAt)), styles["cell"]),
        ],
        [
            Paragraph("Confirmed By", styles["cell_bold"]),
            Paragraph(_esc(summary.confirmedBy), styles["cell"]),
            Paragraph("AI Generator", styles["cell_bold"]),
            Paragraph(generator_label, styles["cell"]),
        ],
        [
            Paragraph("AI Report ID", styles["cell_bold"]),
            Paragraph(_esc(summary.aiReportId), styles["cell"]),
            Paragraph("Draft Revision", styles["cell_bold"]),
            Paragraph(f"rev {detail.draftRevision}", styles["cell"]),
        ],
        [
            Paragraph("Draft ID", styles["cell_bold"]),
            Paragraph(_esc(detail.draftId), styles["cell"]),
            Paragraph("Trạng thái", styles["cell_bold"]),
            Paragraph("Hiện hành" if summary.isCurrent else "Lịch sử", styles["cell"]),
        ],
    ]
    meta_table = Table(
        meta_rows,
        colWidths=[28 * mm, 64 * mm, 32 * mm, frame_width - 124 * mm],
    )
    meta_table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F8FAFC")),
                ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#F8FAFC")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(meta_table)

    story.append(
        Paragraph(
            "II. Nội dung báo cáo đã xác nhận (Phân tách AI sơ bộ và Bác sĩ xác nhận)",
            styles["section"],
        )
    )
    if detail.statements:
        for stmt in detail.statements:
            origin_label = (
                "AI_GENERATED — AI sơ bộ (giữ nguyên)"
                if stmt.origin == "AI_GENERATED"
                else "DOCTOR_AUTHORED — Bác sĩ xác nhận chỉnh sửa"
            )
            ev_text = (
                ", ".join(_esc(eid) for eid in stmt.evidenceIds)
                if stmt.evidenceIds
                else "Không có citation AI (nội dung bác sĩ biên soạn)"
            )
            story.append(
                Paragraph(
                    f"• <b>[{_esc(stmt.statementId)}]</b> [{_esc(origin_label)}]<br/>"
                    f"{_esc(stmt.text)}<br/>"
                    f"<i>Nguồn tham chiếu: {ev_text}</i>",
                    styles["body"],
                )
            )
    else:
        story.append(
            Paragraph(
                "• Không còn nhận định hiệu lực nào trong bản xác nhận.",
                styles["muted"],
            )
        )

    removed_ids = [
        edit.statementId for edit in detail.content.edits if edit.replacement is None
    ]
    story.append(
        Paragraph("III. Nhận định AI đã được bác sĩ loại bỏ", styles["section"])
    )
    if removed_ids:
        for sid in removed_ids:
            story.append(
                Paragraph(
                    f"• <b>[{_esc(sid)}]</b> Đã được bác sĩ loại bỏ khỏi bản xác nhận.",
                    styles["muted"],
                )
            )
    else:
        story.append(
            Paragraph("• Không có nhận định AI nào bị loại bỏ.", styles["muted"])
        )

    story.append(Paragraph("IV. Ghi chú bổ sung của bác sĩ", styles["section"]))
    if detail.content.notes:
        for line in detail.content.notes.splitlines() or [detail.content.notes]:
            story.append(Paragraph(_esc(line), styles["body"]))
    else:
        story.append(
            Paragraph("• Chưa có dữ liệu (không có ghi chú bổ sung).", styles["muted"])
        )

    doc.build(story, onFirstPage=_draw_chrome, onLaterPages=_draw_chrome)
    return buffer.getvalue()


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
