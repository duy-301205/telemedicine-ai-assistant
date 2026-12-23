"""JSON and PDF export renderer built on the shared ExportProjection DTO."""

import json
from datetime import timedelta, timezone
from importlib.resources import as_file, files
from io import BytesIO
from pathlib import Path
from unicodedata import normalize
from xml.sax.saxutils import escape

from pydantic import Field, ValidationError
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.modules.reports.schemas import (
    ExportFormat,
    ExportProjection,
    MedicalFact,
    ReportDocument,
    ReportGroup,
)

_FONT_REGULAR = "NotoSans-Regular"
_FONT_BOLD = "NotoSans-Bold"
_FONT_FAMILY = "NotoSans"

_GROUP_TITLES: tuple[tuple[ReportGroup, str], ...] = (
    ("symptoms", "Triệu chứng"),
    ("medical_history", "Tiền sử"),
    ("medications", "Thuốc"),
    ("allergies", "Dị ứng"),
    ("lab_test_times", "Thời điểm xét nghiệm"),
    ("xray", "X-quang ngực thẳng"),
)


class ReportExportError(RuntimeError):
    """Raised when rendering an export artifact fails safely."""


def _esc(value: object) -> str:
    text = normalize("NFC", str(value))
    return escape(text, {'"': "&quot;", "'": "&apos;"})


def _fmt_dt(value) -> str:
    if value is None:
        return "—"
    return value.astimezone(timezone(timedelta(hours=7))).strftime(
        "%H:%M · %d/%m/%Y (UTC+7)"
    )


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


_STATE = {
    "valid": "Hợp lệ",
    "missing": "Chưa tải lên",
    "failed": "Xử lý lỗi",
    "not_processed": "Chưa xử lý",
    "in_progress": "Đang xử lý",
    "partial": "Chỉ đọc được một phần",
    "no_fixture": "Chưa có dữ liệu mô phỏng",
    "not_in_source": "Không ghi nhận trong nguồn",
    "unverified": "Chưa xác minh",
}


def _styles():
    def style(name, size, color, bold=False, **kwargs):
        return ParagraphStyle(
            name,
            fontName=_FONT_BOLD if bold else _FONT_REGULAR,
            fontSize=size,
            leading=size * 1.45,
            textColor=colors.HexColor(color),
            spaceAfter=5,
            **kwargs,
        )

    return {
        "title": style("title", 19, "#102D46", True),
        "subtitle": style("subtitle", 10, "#38546A"),
        "group": style(
            "group",
            12,
            "#005F68",
            True,
            keepWithNext=True,
            spaceBefore=10,
            backColor=colors.HexColor("#EAF6F5"),
            borderPadding=4,
            leftIndent=5,
        ),
        "body": style(
            "body",
            10.5,
            "#162D43",
            leftIndent=16,
            bulletIndent=4,
            bulletFontName=_FONT_BOLD,
            bulletColor=colors.HexColor("#087982"),
        ),
        "muted": style("muted", 9, "#485E70", leftIndent=5),
        "warning": style(
            "warning",
            9.5,
            "#85450C",
            leftIndent=6,
            spaceBefore=8,
            borderPadding=5,
            backColor=colors.HexColor("#FFF4DE"),
        ),
    }


def _document(story, title, version, case_id, subject, status):
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=21 * mm,
        bottomMargin=19 * mm,
        title=title,
        subject=subject,
        author="Telemedicine",
    )

    def chrome(canvas, doc):
        canvas.saveState()
        left, right = 20 * mm, A4[0] - 20 * mm
        y = A4[1] - 14 * mm
        canvas.setFillColor(colors.HexColor("#006975"))
        canvas.setFont(_FONT_BOLD, 9)
        canvas.drawString(left, y, "TELEMEDICINE    /    " + status)
        canvas.drawRightString(
            right, y, f"Ca {str(case_id)[:8].upper()}   ·   Phiên bản v{version}"
        )
        canvas.setStrokeColor(colors.HexColor("#9FC9CB"))
        canvas.line(left, y - 7, right, y - 7)
        canvas.line(left, 15 * mm, right, 15 * mm)
        canvas.setFont(_FONT_REGULAR, 8)
        canvas.setFillColor(colors.HexColor("#405B70"))
        canvas.drawString(
            left,
            10 * mm,
            "Hỗ trợ hội chẩn   ·   Không phải chẩn đoán xác định hoặc chỉ định điều trị",
        )
        canvas.drawRightString(right, 10 * mm, f"Trang {canvas.getPageNumber()}")
        canvas.restoreState()

    doc.build(story, onFirstPage=chrome, onLaterPages=chrome)
    return buffer.getvalue()


class PrintableReport(ReportDocument):
    facts: list[MedicalFact] = Field(default_factory=list, exclude=True)


_STATUS = {
    "ordered": "Đã có y lệnh",
    "administered": "Đã thực hiện",
    "home_current": "Đang dùng",
    "stopped": "Đã ngừng",
    "planned": "Dự kiến",
    "unknown": "Chưa rõ trạng thái",
}
_EVENTS = {"order": "Chỉ định", "collection": "Lấy mẫu", "result": "Trả kết quả"}


def clinical_rows(statements, facts):
    from app.modules.reports.schemas import ClinicalRow

    result = []
    for group in ("medications", "lab_test_times"):
        selected = [s for s in statements if s.group == group]
        links = {}
        rows, _ = _table_rows(
            group,
            [(s.text, False, "") for s in selected],
            facts,
            dict(_GROUP_TITLES)[group],
            links,
        )
        for row in rows:
            result.append(
                ClinicalRow(
                    statementIds=[selected[i].id for i in links[id(row)]],
                    cells={k: v for k, v in row.items() if v},
                )
            )
    return result


def _table_rows(group, items, facts, title, links=None):
    # Never infer a dose, time or subject from a sentence.
    from app.modules.extraction.provider import _format_display_value

    candidates = {}
    for fact in facts:
        if fact.group == group:
            candidates.setdefault(fact.value, []).append(fact)
    rows, prose, anchors = [], [], {}
    for index, (text, edited, note) in enumerate(items):
        value = text.removeprefix(title + ": ")
        matches = candidates.get(value, [])
        fact = matches[0] if len(matches) == 1 else None
        m = fact.metadata if fact else None
        if (
            edited
            or not m
            or not fact.citation
            or m.assertion != "present"
            or m.warning_codes
            or m.reaction
            or len(value) > 240
            or "không khả dụng" in note
        ):
            prose.append((text, edited, note))
            continue
        # Strip only a suffix exactly reproducible from the stored attributes.
        name = value.rpartition(" (")[0] or value
        if _format_display_value({"value": name, **m.model_dump()}, group) != value:
            name = value
        if (
            group == "medications"
            and not (m.event or m.test_name)
            and (
                m.dose
                or m.route
                or m.frequency
                or m.time
                or m.status in _STATUS
                and m.status != "unknown"
            )
        ):
            rows.append(
                {
                    "Thuốc": name,
                    "Dạng": m.formulation,
                    "Liều": m.dose,
                    "Cách dùng": " · ".join(filter(None, [m.route, m.frequency])),
                    "Trạng thái": _STATUS.get(m.status),
                    "Thời gian": m.time,
                    "Chủ thể": m.subject,
                    "Nguồn": note,
                }
            )
            if links is not None:
                links[id(rows[-1])] = [index]
        elif (
            group == "lab_test_times"
            and m.event in _EVENTS
            and m.time
            and m.test_name
            and not any((m.status, m.formulation, m.dose, m.frequency, m.route))
        ):
            event = _EVENTS[m.event]
            refs = [
                c
                for c in [fact.citation, *fact.additional_citations]
                if c.sourceText.strip() == m.test_name
            ]
            key = (
                (refs[0].model_dump_json(), m.subject, note) if len(refs) == 1 else None
            )
            label = (
                m.test_name
                if name in (m.test_name, m.time)
                else name + " · " + m.test_name
            )
            row = anchors.get(key)
            if row and (row.get(event) or row["Xét nghiệm"] != label):
                anchors[key] = False
                row = None
            if not row:
                row = {
                    "Xét nghiệm": label,
                    "Chỉ định": None,
                    "Lấy mẫu": None,
                    "Trả kết quả": None,
                    "Chủ thể": m.subject,
                    "Nguồn": note,
                }
                rows.append(row)
                if key is not None and anchors.get(key) is not False:
                    anchors[key] = row
            row[event] = m.time
            if links is not None:
                links.setdefault(id(row), []).append(index)
        else:
            prose.append((text, edited, note))
    return rows, prose


def _clinical_table(rows):
    columns = [k for k in rows[0] if any(row[k] for row in rows)]
    weights = [
        {
            "Thuốc": 1.9,
            "Xét nghiệm": 1.8,
            "Dạng": 0.85,
            "Nguồn": 0.85,
            "Thời gian": 1.35,
            "Cách dùng": 1.3,
        }.get(key, 1.1)
        for key in columns
    ]
    widths = [(A4[0] - 36 * mm - 12) * w / sum(weights) for w in weights]
    head = ParagraphStyle(
        "head", fontName=_FONT_BOLD, fontSize=9, leading=12, textColor=colors.white
    )
    cell = ParagraphStyle(
        "cell",
        fontName=_FONT_REGULAR,
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#162D43"),
    )
    data = [[Paragraph(k, head) for k in columns]]
    for row in rows:
        data.append([Paragraph(_esc(row[k] or "—"), cell) for k in columns])
    return Table(
        data,
        colWidths=widths,
        repeatRows=1,
        spaceBefore=4,
        spaceAfter=6,
        style=TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#126573")),
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [colors.white, colors.HexColor("#F1F7F8")],
                ),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor("#CDDFE3")),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        ),
    )


def _groups(story, styles, rows, gaps, facts):
    titles = dict(_GROUP_TITLES)
    titles["other"] = "Nhận định khác"
    number = 0
    for group, title in titles.items():
        items = rows.get(group, [])
        if not items and group not in gaps:
            continue
        number += 1
        story.append(Paragraph(f"{number}. {title}", styles["group"]))
        if group in ("medications", "lab_test_times"):
            tabular, items = _table_rows(group, items, facts, title)
            if tabular:
                story.append(_clinical_table(tabular))
        for text, edited, note in items:
            if not edited:
                text = text.removeprefix(title + ": ")
            label = (
                '<font color="#006975"><b>Bác sĩ sửa</b></font> · ' if edited else ""
            )
            suffix = (
                f'  <font size="9" color="#485E70">({_esc(note)})</font>'
                if note
                else ""
            )
            story.append(
                Paragraph(
                    label + _esc(text).replace("\n", "<br/>") + suffix,
                    styles["body"],
                    bulletText="•",
                )
            )
        if group in gaps:
            story.append(Paragraph(_STATE[gaps[group]], styles["muted"]))


def _render_pdf_bytes(
    projection: ReportDocument, font_dir: Path | None, facts=()
) -> bytes:
    _register_fonts(font_dir)
    styles = _styles()
    title = "BÁO CÁO SƠ BỘ HỘI CHẨN"
    story = [
        Paragraph(title, styles["title"]),
        Paragraph(
            f"Mock AI   ·   {_fmt_dt(projection.createdAt)}   ·   Chưa được bác sĩ xác nhận",
            styles["subtitle"],
        ),
        Paragraph(_esc(projection.warning), styles["warning"]),
    ]
    sources = [
        ("Hồ sơ" if p.kind == "medical_record" else "X-quang") + " — " + _STATE[p.state]
        for p in projection.provenance
    ]
    story.append(Spacer(1, 6))
    story.append(Paragraph("     |     ".join(sources), styles["subtitle"]))
    evidence = {e.id: e for e in projection.evidence}
    rows = {}
    for stmt in projection.statements:
        refs = []
        for eid in stmt.evidenceIds:
            ev = evidence[eid]
            if ev.availability == "unavailable":
                refs.append("Nguồn không khả dụng")
            elif ev.citation:
                refs.append(f"Trang {ev.citation.page}")
        rows.setdefault(stmt.group, []).append(
            (stmt.text, False, ", ".join(dict.fromkeys(refs)))
        )
    _groups(
        story, styles, rows, {gap.group: gap.reason for gap in projection.gaps}, facts
    )
    if projection.checklist:
        story.append(Paragraph("Cần đối chiếu trước hội chẩn", styles["group"]))
        for item in projection.checklist:
            story.append(Paragraph(_esc(item.text), styles["body"], bulletText="•"))
    if projection.evidence:
        story.append(PageBreak())
        story.append(Paragraph("Đối chiếu nguồn", styles["title"]))
        seen = set()
        for ev in projection.evidence:
            status = "Khả dụng" if ev.availability == "available" else "Không khả dụng"
            if ev.citation:
                line = (
                    f"Trang {ev.citation.page} · {status} — “{ev.citation.sourceText}”"
                )
            elif ev.xray:
                line = f"X-quang · {status} — {ev.xray.label} · {ev.xray.score}"
            else:
                line = status
            if line not in seen:
                story.append(Paragraph(_esc(line), styles["body"], bulletText="•"))
                seen.add(line)
    return _document(
        story,
        title,
        projection.version,
        projection.caseId,
        f"{projection.caseId} / {projection.id}",
        "SƠ BỘ · MOCK AI",
    )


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
                return _render_pdf_bytes(
                    validated, self._font_dir, getattr(projection, "facts", ())
                )
            except ReportExportError:
                raise
            except Exception as exc:  # pragma: no cover - defensive boundary
                raise ReportExportError("REPORT_EXPORT_FAILED") from exc

        raise ValueError(f"Unsupported export format: {format}")


DEFAULT_REPORT_RENDERER = ReportExportRenderer()
