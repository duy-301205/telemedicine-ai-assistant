"""JSON and PDF export renderer built on the shared ExportProjection DTO."""

import json
from datetime import UTC
from importlib.resources import as_file, files
from io import BytesIO
from pathlib import Path
from unicodedata import normalize
from xml.sax.saxutils import escape

from pydantic import ValidationError
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.modules.reports.schemas import (
    Evidence,
    ExportFormat,
    ExportProjection,
    ReportDocument,
    ReportGroup,
)

_FONT_REGULAR = "NotoSans-Regular"
_FONT_BOLD = "NotoSans-Bold"
_FONT_FAMILY = "NotoSans"

_GROUP_TITLES: tuple[tuple[ReportGroup, str], ...] = (
    ("symptoms", "1. Triệu chứng (symptoms)"),
    ("medical_history", "2. Tiền sử (medical_history)"),
    ("medications", "3. Thuốc (medications)"),
    ("allergies", "4. Dị ứng (allergies)"),
    ("lab_test_times", "5. Thời điểm xét nghiệm (lab_test_times)"),
    ("xray", "6. X-quang ngực thẳng (xray)"),
)


class ReportExportError(RuntimeError):
    """Raised when rendering an export artifact fails safely."""


def _esc(value: object) -> str:
    text = normalize("NFC", str(value))
    return escape(text, {'"': "&quot;", "'": "&apos;"})


def _fmt_dt(value) -> str:
    if value is None:
        return "—"
    return value.astimezone(UTC).isoformat(timespec="seconds")


def _register_fonts(font_dir: Path | None) -> None:
    if font_dir is not None:
        regular_path = font_dir / f"{_FONT_REGULAR}.ttf"
        bold_path = font_dir / f"{_FONT_BOLD}.ttf"
        if not regular_path.is_file() or not bold_path.is_file():
            raise ReportExportError("REPORT_EXPORT_FAILED")
        pdfmetrics.registerFont(TTFont(_FONT_REGULAR, str(regular_path)))
        pdfmetrics.registerFont(TTFont(_FONT_BOLD, str(bold_path)))
        pdfmetrics.registerFontFamily(
            _FONT_FAMILY,
            normal=_FONT_REGULAR,
            bold=_FONT_BOLD,
            italic=_FONT_REGULAR,
            boldItalic=_FONT_BOLD,
        )
        return

    registered = set(pdfmetrics.getRegisteredFontNames())
    if _FONT_REGULAR in registered and _FONT_BOLD in registered:
        return

    assets = files("app.modules.reports").joinpath("assets")
    for font_name in (_FONT_REGULAR, _FONT_BOLD):
        resource = assets.joinpath(f"{font_name}.ttf")
        if not resource.is_file():
            raise ReportExportError("REPORT_EXPORT_FAILED")
        with as_file(resource) as path:
            pdfmetrics.registerFont(TTFont(font_name, str(path)))
    pdfmetrics.registerFontFamily(
        _FONT_FAMILY,
        normal=_FONT_REGULAR,
        bold=_FONT_BOLD,
        italic=_FONT_REGULAR,
        boldItalic=_FONT_BOLD,
    )


def _styles() -> dict[str, ParagraphStyle]:
    return {
        "title": ParagraphStyle(
            "ReportTitle",
            fontName=_FONT_BOLD,
            fontSize=15,
            leading=20,
            textColor=colors.HexColor("#0F172A"),
            spaceAfter=4,
            splitLongWords=1,
        ),
        "subtitle": ParagraphStyle(
            "ReportSubtitle",
            fontName=_FONT_BOLD,
            fontSize=9.5,
            leading=13.5,
            textColor=colors.HexColor("#92400E"),
            spaceAfter=6,
            splitLongWords=1,
        ),
        "warning": ParagraphStyle(
            "ReportWarning",
            fontName=_FONT_REGULAR,
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#78350F"),
            splitLongWords=1,
        ),
        "section": ParagraphStyle(
            "ReportSection",
            fontName=_FONT_BOLD,
            fontSize=11,
            leading=15.5,
            textColor=colors.HexColor("#1E3A8A"),
            spaceBefore=10,
            spaceAfter=4,
            keepWithNext=True,
            splitLongWords=1,
        ),
        "group": ParagraphStyle(
            "ReportGroup",
            fontName=_FONT_BOLD,
            fontSize=9.5,
            leading=13.5,
            textColor=colors.HexColor("#1E293B"),
            spaceBefore=6,
            spaceAfter=2,
            keepWithNext=True,
            splitLongWords=1,
        ),
        "body": ParagraphStyle(
            "ReportBody",
            fontName=_FONT_REGULAR,
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#0F172A"),
            spaceAfter=3,
            splitLongWords=1,
        ),
        "muted": ParagraphStyle(
            "ReportMuted",
            fontName=_FONT_REGULAR,
            fontSize=8.5,
            leading=12,
            textColor=colors.HexColor("#475569"),
            spaceAfter=3,
            splitLongWords=1,
        ),
        "cell": ParagraphStyle(
            "ReportCell",
            fontName=_FONT_REGULAR,
            fontSize=8.5,
            leading=11.5,
            textColor=colors.HexColor("#0F172A"),
            splitLongWords=1,
        ),
        "cell_bold": ParagraphStyle(
            "ReportCellBold",
            fontName=_FONT_BOLD,
            fontSize=8.5,
            leading=11.5,
            textColor=colors.HexColor("#0F172A"),
            splitLongWords=1,
        ),
    }


def _format_evidence_line(ev: Evidence) -> str:
    if ev.kind == "citation" and ev.citation is not None:
        rect = ev.citation.rect
        return (
            f"<b>[{_esc(ev.id)}]</b> (citation · availability: {_esc(ev.availability)}) — "
            f"Doc {_esc(ev.citation.documentId)}, trang {ev.citation.page}, "
            f"rect=({rect.left}, {rect.top}, {rect.right}, {rect.bottom})<br/>"
            f"Trích dẫn: {_esc(ev.citation.sourceText)}"
        )
    if ev.kind == "xray" and ev.xray is not None:
        if ev.xray.rois:
            roi_desc = "; ".join(
                f"{_esc(r.id)}(x={r.x}, y={r.y}, w={r.width}, h={r.height})"
                for r in ev.xray.rois
            )
        else:
            roi_desc = "Không có ROI"
        return (
            f"<b>[{_esc(ev.id)}]</b> (xray · availability: {_esc(ev.availability)}) — "
            f"Image {_esc(ev.xray.imageId)}, attempt {_esc(ev.xray.attemptId)}, "
            f"nhãn {_esc(ev.xray.label)}, điểm {ev.xray.score}<br/>"
            f"ROI: {roi_desc}"
        )
    return f"<b>[{_esc(ev.id)}]</b> ({_esc(ev.kind)} · availability: {_esc(ev.availability)})"


def _render_pdf_bytes(projection: ReportDocument, font_dir: Path | None) -> bytes:
    _register_fonts(font_dir)
    styles = _styles()
    buffer = BytesIO()
    margin = 18 * mm
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=22 * mm,
        bottomMargin=20 * mm,
        title="Bao cao so bo hoi chan (Mock AI)",
        author="Telemedicine AI Mock",
    )
    frame_width = A4[0] - 2 * margin

    def _draw_chrome(canvas, _doc) -> None:
        canvas.saveState()
        page_w, page_h = A4
        canvas.setFont(_FONT_BOLD, 8)
        canvas.setFillColor(colors.HexColor("#475569"))
        canvas.drawString(margin, page_h - 12 * mm, "BÁO CÁO SƠ BỘ HỘI CHẨN (MOCK AI)")
        canvas.setFont(_FONT_REGULAR, 8)
        canvas.drawRightString(
            page_w - margin,
            page_h - 12 * mm,
            f"v{projection.version} · {projection.id}",
        )
        canvas.setStrokeColor(colors.HexColor("#CBD5E1"))
        canvas.line(margin, page_h - 14.5 * mm, page_w - margin, page_h - 14.5 * mm)

        canvas.line(margin, 14 * mm, page_w - margin, 14 * mm)
        canvas.setFont(_FONT_REGULAR, 8)
        canvas.drawString(
            margin,
            9.5 * mm,
            "Tài liệu hỗ trợ chuẩn bị hội chẩn — Không phải chẩn đoán xác định",
        )
        canvas.drawRightString(
            page_w - margin, 9.5 * mm, f"Trang {canvas.getPageNumber()}"
        )
        canvas.restoreState()

    story = [
        Paragraph("BÁO CÁO SƠ BỘ HỘI CHẨN (MOCK AI)", styles["title"]),
        Paragraph(
            f"Trạng thái: {_esc(projection.status)} — Báo cáo sơ bộ hỗ trợ chuẩn bị hội chẩn, chưa được bác sĩ xác nhận.",
            styles["subtitle"],
        ),
    ]

    warning_table = Table(
        [
            [
                Paragraph(
                    f"<b>Cảnh báo giới hạn:</b> {_esc(projection.warning)}",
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

    story.append(Paragraph("I. Thông tin định danh & phiên bản", styles["section"]))
    meta_rows = [
        [
            Paragraph("Report ID", styles["cell_bold"]),
            Paragraph(_esc(projection.id), styles["cell"]),
            Paragraph("Version", styles["cell_bold"]),
            Paragraph(
                f"v{projection.version} (schema v{projection.schemaVersion})",
                styles["cell"],
            ),
        ],
        [
            Paragraph("Case ID", styles["cell_bold"]),
            Paragraph(_esc(projection.caseId), styles["cell"]),
            Paragraph("Created At (UTC)", styles["cell_bold"]),
            Paragraph(_esc(_fmt_dt(projection.createdAt)), styles["cell"]),
        ],
        [
            Paragraph("Generator", styles["cell_bold"]),
            Paragraph(
                f"{_esc(projection.generator.id)} v{_esc(projection.generator.version)}",
                styles["cell"],
            ),
            Paragraph("Status", styles["cell_bold"]),
            Paragraph(_esc(projection.status), styles["cell"]),
        ],
    ]
    meta_table = Table(
        meta_rows,
        colWidths=[28 * mm, 64 * mm, 30 * mm, frame_width - 122 * mm],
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

    story.append(Paragraph("II. Nguồn dữ liệu & Provenance", styles["section"]))
    prov_rows = [
        [
            Paragraph("Nguồn", styles["cell_bold"]),
            Paragraph("Trạng thái", styles["cell_bold"]),
            Paragraph("Resource / Attempt ID", styles["cell_bold"]),
            Paragraph("Provider & Cập nhật", styles["cell_bold"]),
        ]
    ]
    for prov in projection.provenance:
        res_text = _esc(prov.resourceId) if prov.resourceId else "—"
        if prov.attemptId:
            res_text = f"{res_text}<br/>attempt: {_esc(prov.attemptId)}"
        prov_name = _esc(prov.providerId or "—")
        if prov.providerVersion:
            prov_name = f"{prov_name} v{_esc(prov.providerVersion)}"
        prov_rows.append(
            [
                Paragraph(_esc(prov.kind), styles["cell"]),
                Paragraph(_esc(prov.state), styles["cell"]),
                Paragraph(res_text, styles["cell"]),
                Paragraph(
                    f"{prov_name}<br/>{_esc(_fmt_dt(prov.resultUpdatedAt))}",
                    styles["cell"],
                ),
            ]
        )
    prov_table = Table(
        prov_rows,
        colWidths=[28 * mm, 24 * mm, 68 * mm, frame_width - 120 * mm],
        repeatRows=1,
    )
    prov_table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F1F5F9")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(prov_table)

    story.append(
        Paragraph("III. Nội dung tổng hợp (Hồ sơ bệnh án & X-quang)", styles["section"])
    )
    gap_by_group = {gap.group: gap.reason for gap in projection.gaps}
    for group_key, group_title in _GROUP_TITLES:
        story.append(Paragraph(_esc(group_title), styles["group"]))
        group_stmts = [s for s in projection.statements if s.group == group_key]
        if group_stmts:
            for stmt in group_stmts:
                ev_refs = ", ".join(_esc(eid) for eid in stmt.evidenceIds)
                story.append(
                    Paragraph(
                        f"• <b>[{_esc(stmt.id)}]</b> {_esc(stmt.text)} "
                        f"<i>(Evidence: {ev_refs})</i>",
                        styles["body"],
                    )
                )
        elif group_key in gap_by_group:
            story.append(
                Paragraph(
                    f"• Trạng thái thiếu dữ liệu: <b>{_esc(gap_by_group[group_key])}</b> "
                    "(không tự suy diễn hoặc kết luận âm tính).",
                    styles["muted"],
                )
            )
        else:
            story.append(
                Paragraph("• Không có nhận định được ghi nhận.", styles["muted"])
            )

    story.append(Paragraph("IV. Mục thiếu dữ liệu & Cần đối chiếu", styles["section"]))
    if projection.gaps:
        for gap in projection.gaps:
            story.append(
                Paragraph(
                    f"• Nhóm <b>{_esc(gap.group)}</b>: lý do <b>{_esc(gap.reason)}</b>",
                    styles["body"],
                )
            )
    else:
        story.append(Paragraph("• Không có mục thiếu dữ liệu.", styles["muted"]))

    story.append(Paragraph("V. Checklist chuẩn bị hội chẩn", styles["section"]))
    if projection.checklist:
        for item in projection.checklist:
            story.append(
                Paragraph(
                    f"☐ <b>[{_esc(item.id)}]</b> ({_esc(item.reason)}) {_esc(item.text)}",
                    styles["body"],
                )
            )
    else:
        story.append(Paragraph("• Không có mục checklist.", styles["muted"]))

    story.append(Paragraph("VI. Tham chiếu bằng chứng (Evidence)", styles["section"]))
    if projection.evidence:
        for ev in projection.evidence:
            story.append(Paragraph(_format_evidence_line(ev), styles["body"]))
    else:
        story.append(Paragraph("• Không có tham chiếu bằng chứng.", styles["muted"]))

    doc.build(story, onFirstPage=_draw_chrome, onLaterPages=_draw_chrome)
    return buffer.getvalue()


class ReportExportRenderer:
    """Pure ReportRenderer implementation producing UTF-8 JSON and A4 PDF."""

    def __init__(self, *, font_dir: Path | None = None) -> None:
        self._font_dir = font_dir

    def render(self, projection: ExportProjection, format: ExportFormat) -> bytes:
        if not isinstance(projection, ReportDocument):
            raise TypeError("Expected an ExportProjection (ReportDocument) instance.")
        try:
            validated = ReportDocument.model_validate(projection.model_dump())
        except ValidationError:
            raise

        if format == "json":
            return json.dumps(
                validated.model_dump(mode="json"),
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


DEFAULT_REPORT_RENDERER = ReportExportRenderer()
