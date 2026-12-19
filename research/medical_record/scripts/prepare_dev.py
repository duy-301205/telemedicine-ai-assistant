"""Generate reproducible synthetic micro-cases. No model, credentials or cloud approval."""

import hashlib
import io
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from app.modules.extraction.real_ai.extraction_schema import Groups

ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT.parents[1] / "backend/app/modules/reports/assets/NotoSans-Regular.ttf"
S, H, M, A, T = Groups.model_fields


def fact(
    group, value, assertion="present", *, subject=None, time=None, dose=None, lines=(1,)
):
    return dict(
        group=group,
        value=value,
        assertion=assertion,
        context=dict(subject=subject, time=time, dose=dose),
        lines=lines,
    )


# One-based source lines. Each hybrid uses one native page then one raster page.
CASES = [
    ("native", ["Ho khan 3 ngày"], [fact(S, "Ho khan", time="3 ngày")]),
    ("native", ["Tiền sử hen"], [fact(H, "hen")]),
    ("native", ["Dị ứng Penicillin"], [fact(A, "Penicillin")]),
    ("native", ["Khám định kỳ", ""], []),
    ("polarity", ["Không sốt."], [fact(S, "sốt", "negated")]),
    (
        "polarity",
        ["Không những ho mà còn khó thở."],
        [fact(S, "ho"), fact(S, "khó thở")],
    ),
    ("polarity", ["Nghi ngờ dị ứng thuốc A"], [fact(A, "thuốc A", "uncertain")]),
    (
        "family",
        ["Mẹ bệnh nhân có tiền sử tăng huyết áp."],
        [fact(H, "tăng huyết áp", subject="Mẹ bệnh nhân")],
    ),
    ("family", ["Bố có tiền sử hen."], [fact(H, "hen", subject="Bố")]),
    (
        "family",
        ["Mẹ có tiền sử hen.", "Bệnh nhân có tiền sử viêm xoang."],
        [
            fact(H, "hen", subject="Mẹ"),
            fact(H, "viêm xoang", subject="Bệnh nhân", lines=(2,)),
        ],
    ),
    ("medication", ["Metformin đã ngừng từ tháng trước."], []),
    (
        "medication",
        ["Thuốc đang sử dụng", "Metformin"],
        [fact(M, "Metformin", lines=(1, 2))],
    ),
    (
        "medication",
        ["Đang dùng A 5 mg và B 10 mg"],
        [fact(M, "A", dose="5 mg"), fact(M, "B", dose="10 mg")],
    ),
    (
        "medication",
        ["Đang dùng C 2,5 mg", "Dự kiến dùng D 10 mg"],
        [fact(M, "C", dose="2,5 mg")],
    ),
    ("lab", ["Ngày lấy mẫu", "12/12/2026"], [fact(T, "12/12/2026", lines=(1, 2))]),
    (
        "lab",
        ["Ngày nhập viện 01/12", "Lấy máu lúc 08:30"],
        [fact(T, "08:30", lines=(2,))],
    ),
    ("lab", ["Xét nghiệm 02/12"], [fact(T, "02/12")]),
    ("abbreviation", ["Tiền sử THA và ĐTĐ"], [fact(H, "THA"), fact(H, "ĐTĐ")]),
    (
        "conflict",
        ["Có sốt.", "Không sốt."],
        [fact(S, "sốt", "conflicting", lines=(1, 2))],
    ),
    ("scan", ["Ho có đờm"], [fact(S, "Ho có đờm")]),
    ("scan", ["Không dị ứng thuốc"], [fact(A, "dị ứng thuốc", "negated")]),
    ("scan", ["Đang dùng A 0,5 mg"], [fact(M, "A", dose="0,5 mg")]),
    (
        "hybrid",
        ["Đau đầu", "Lấy mẫu 09:15"],
        [fact(S, "Đau đầu"), fact(T, "09:15", lines=(2,))],
    ),
    (
        "hybrid",
        ["Tiền sử hen phế quản", "Không sốt"],
        [fact(H, "hen phế quản"), fact(S, "sốt", "negated", lines=(2,))],
    ),
]


def build(number, kind, lines, facts):
    buf = io.BytesIO()
    pdfmetrics.registerFont(TTFont("DevSans", str(FONT)))
    c = Canvas(buf, pagesize=(400, 500), invariant=1)
    sources = []
    for i, line in enumerate(lines, 1):
        page = i if kind == "hybrid" or number == 4 else 1
        if page == 2:
            c.showPage()
        if kind == "scan" or (kind == "hybrid" and page == 2):
            img = Image.new("RGB", (800, 1000), "white")
            ImageDraw.Draw(img).text(
                (60, 90), line, font=ImageFont.truetype(str(FONT), 24), fill="black"
            )
            c.drawImage(ImageReader(img), 0, 0, 400, 500)
        elif line:
            c.setFont("DevSans", 12)
            if number == 15:
                if i == 1:
                    c.grid([20, 180, 370], [450, 410, 370])
                c.drawString(30 if i == 1 else 190, 425, line)
            else:
                c.drawString(25, 450 - (i - 1) * 30, line)
        sources.append(dict(page=page, quote=line))
    c.showPage()
    c.save()
    gold = []
    for f in facts:
        row = f.copy()
        row["evidence"] = [sources[i - 1] for i in row.pop("lines")]
        gold.append(row)
    return buf.getvalue(), gold


def prepare(folder):
    folder.mkdir(parents=True, exist_ok=False)
    records = []
    for number, case in enumerate(CASES, 1):
        code = f"DEV{number:03}"
        data, gold = build(number, *case)
        digest = hashlib.sha256(data).hexdigest()
        (folder / f"{code}.pdf").write_bytes(data)
        label = dict(
            id=code,
            sha256=digest,
            review="draft",
            facts=gold,
            missing=[
                g for g in Groups.model_fields if not any(f["group"] == g for f in gold)
            ],
        )
        (folder / f"{code}.json").write_text(
            json.dumps(label, ensure_ascii=False, indent=2), encoding="utf8"
        )
        records.append(dict(id=code, category=case[0], sha256=digest))
    manifest = dict(split="development", review="draft", cases=records)
    (folder / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf8"
    )


if __name__ == "__main__":
    prepare(ROOT / "datasets/development/mt1-24")
