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


def test_integer_label_can_repeat_a_coefficient_or_exponent():
    label = _recover("y=x+1 (1)\r\n", "y=x+1", 10)
    assert label == "1"
    assert _equation_latex("y=x+1", label) == "$$\ny=x+1 \\tag{1}\n$$"
    assert _recover("y=x²(2)", "y=x^{2}", 12) == "2"
    assert _recover("y=x(12)", "y=x ( 1 2 )", 0) is None
    assert _recover("y=x\r\n(13)", "y=x + { 1 3 }", 5) == "13"


def test_integer_label_already_in_latex_is_indexed_without_an_extra_tag():
    latex = r"y=x+1 \quad ( 1 ) \quad"
    label = _recover("y=x+1 (1)", latex, 20)
    assert label == "1"
    assert _equation_latex(latex, label) == "$$\ny=x+1 \\quad ( 1 )\n$$"
    assert _equation_latex("z=10 ( 10 )", "1") == "$$\nz=10 ( 10 ) \\tag{1}\n$$"


def test_overlapping_prose_requires_an_independent_numbered_latex_row():
    latex = r"x=y \quad ( 3 ) \\ & \text{which is}"
    label = _recover("x=y (3)\r\nwhich is", latex, 12)
    assert label == "3"
    assert r"\tag" not in _equation_latex(latex, label)


@pytest.mark.parametrize(("layer", "latex", "gap"), [
    ("f(1)", "f(1)", 0),
    ("f(1)", "f", 0),
    ("(1)", "", 10),
    ("f(1)", "f(1)", 9),
    ("(1)", "(1)", 12),
    ("x=y (2)", r"x=y \tag{7}", 12),
    ("x=y (2)", r"x=y \quad ( 7 )", 12),
    ("x=y (2)\nwords", r"x=y \quad ( 2 )", 12),
    ("x=y (2)\nwords", r"x=y \quad ( 7 ) \\ words", 12),
    ("x=y (2)\nwords", r"x=y \quad ( 2 ) \\ words", 2),
    ("x=y (2)\nz=w (3)\nwords", r"x=y \quad ( 2 ) \\ words", 12),
    ("x=y (2)\nz=w (3)", r"x=y \quad ( 2 ) \\ z=w \quad ( 3 )", 12),
])
def test_ambiguous_or_conflicting_integer_candidates_are_declined(layer, latex, gap):
    assert _recover(layer, latex, gap) is None
