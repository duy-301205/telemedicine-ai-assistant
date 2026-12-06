from importlib.resources import as_file, files
from io import BytesIO

import pytest
import reportlab
from pypdf import PdfReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas


@pytest.mark.parametrize("weight", ["Regular", "Bold"])
def test_bundled_font_renders_vietnamese(weight):
    assert reportlab.Version == "5.1.3"
    assets = files("app.modules.reports").joinpath("assets")
    assert assets.joinpath("OFL.txt").is_file()
    name = f"NotoSans-{weight}"
    with as_file(assets.joinpath(f"{name}.ttf")) as path:
        pdfmetrics.registerFont(TTFont(name, str(path)))

    text = "Báo cáo hội chẩn: triệu chứng, tiền sử, dị ứng, xét nghiệm, Đặng."
    output = BytesIO()
    canvas = Canvas(output)
    canvas.setFont(name, 12)
    canvas.drawString(40, 780, text)
    canvas.save()

    page = PdfReader(output).pages[0]
    assert page.extract_text().strip() == text
    fonts = page["/Resources"]["/Font"]
    assert any(
        "/FontFile2" in font.get_object().get("/FontDescriptor", {})
        for font in fonts.values()
    )
