"""A Mathematical Pi font says which key was typed, not which sign it prints."""

import pypdfium2 as pdfium
import pytest

from pdf2md.schema import BBox
from pdf2md.scripts import PageChars


def _pdf(tmp_path, runs):
    """One page whose text runs are `(base font, x, y, text)`, with no Unicode map."""
    names = sorted({font for font, *_ in runs})
    content = "".join(
        f"BT /F{names.index(font)} 10 Tf {x} {y} Td ({text}) Tj ET\n"
        for font, x, y, text in runs
    )
    fonts = " ".join(f"/F{i} {5 + i} 0 R" for i in range(len(names)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 4 0 R"
        f" /Resources << /Font << {fonts} >> >> >>",
        f"<< /Length {len(content)} >>\nstream\n{content}endstream",
        *(f"<< /Type /Font /Subtype /Type1 /BaseFont /{name} >>" for name in names),
    ]
    out, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    table = "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    out += (f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{table}"
            f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{len(out)}\n%%EOF")
    path = tmp_path / "pi.pdf"
    path.write_bytes(out.encode("latin-1"))
    return pdfium.PdfDocument(path)


_BOX = BBox(0, 200, 300, 0)
_ONE, _GREEK = "ABCDEF+MathematicalPi-One", "ABCDEF+Universal-GreekwithMathPi"


def test_signs_are_read_from_the_font_that_drew_them(tmp_path):
    pdf = _pdf(tmp_path, [
        (_ONE, 20, 150, "2"), ("Times-Roman", 30, 150, "1.25"),
        (_GREEK, 52, 150, "~"), ("Times-Roman", 58, 150, "7"), (_GREEK, 64, 150, "!"),
    ])
    assert "".join(PageChars(pdf[0]).text_region(_BOX).split()) == "-1.25(7)"


def test_the_same_characters_in_a_text_font_are_left_alone(tmp_path):
    pdf = _pdf(tmp_path, [("Times-Roman", 20, 150, "2 5 ~F!")])
    assert PageChars(pdf[0]).text_region(_BOX).split() == ["2", "5", "~F!"]


def test_a_code_nobody_checked_is_left_as_the_layer_has_it(tmp_path):
    pdf = _pdf(tmp_path, [(_ONE, 20, 150, "9")])
    assert PageChars(pdf[0]).text_region(_BOX).strip() == "9"


def test_line_reading_keeps_its_breaks_and_gains_the_signs(tmp_path):
    pdf = _pdf(tmp_path, [
        ("Times-Roman", 20, 150, "n"), (_ONE, 30, 150, "5"), ("Times-Roman", 40, 150, "52"),
        ("Times-Roman", 20, 120, "next 25"),
    ])
    lines = PageChars(pdf[0]).text_lines(_BOX).splitlines()
    assert ["".join(line.split()) for line in lines] == ["n=52", "next25"]


@pytest.mark.parametrize("code, sign", [("1", "+"), ("2", "-"), ("5", "="), ("6", "±")])
def test_mathematical_pi_one(tmp_path, code, sign):
    assert PageChars(_pdf(tmp_path, [(_ONE, 20, 150, code)])[0]).text_region(_BOX).strip() == sign
