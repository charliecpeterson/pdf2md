"""A decimal in parentheses should not become a label without supporting geometry."""

from types import SimpleNamespace

import pytest

from pdf2md.emit_math import _equation_latex
from pdf2md.enrich import enrich_blocks
from pdf2md.schema import BBox, Block, BlockType


def _recover(layer, latex, gap):
    chars = []
    x = 0
    for c in layer:
        if c == "(":
            x += gap
        chars.append((c, x, 10, x + 5, 20))
        x += 5
    page = SimpleNamespace(
        text_region=lambda _: "".join(c[0] for c in chars),
        region_chars=lambda _: chars,
        reading_disorder=lambda _: 0,
    )
    block = Block("e", BlockType.EQUATION, latex, 1, BBox(0, 22, x, 8))
    enrich_blocks([block], SimpleNamespace(page_chars=lambda _: page))
    return block.extra.get("equation_number")


def test_detached_section_number_reaches_markdown():
    label = _recover("A=B(2.4)\r\n", "A=B", 10)
    assert label == "2.4"
    assert _equation_latex("A=B", label) == "$$\nA=B \\tag{2.4}\n$$"
    assert _recover("A=B ( 12.34a )", "A=B", 12) == "12.34a"


def test_undecodable_glyph_still_occupies_space_before_the_label():
    glyphs = ["A", "=", "", *"(2.4)"]
    assert _recover(glyphs, "A=B", 10) == "2.4"
    assert _recover(glyphs, "A=B", 6) is None


@pytest.mark.parametrize(("layer", "latex", "gap"), [
    ("A=f(2.4)", "A=f", 1),
    ("A=f(2.4)", "A=f", 9),
    ("A=B(2.4)", r"A=B \tag{5}", 20),
    ("A=B(2.4)", "A=B ( 2 . 4 )", 20),
    ("A=B(2.4) + C", "A=B + C", 20),
    ("(2.4)", "", 20),
])
def test_decimal_arguments_duplicates_and_conflicts_are_not_added(layer, latex, gap):
    assert _recover(layer, latex, gap) is None
