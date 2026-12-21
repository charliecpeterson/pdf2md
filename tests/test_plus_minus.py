"""A `±` typeset as an underlined plus is read off the drawn rule."""

from __future__ import annotations

from pdf2md.plus_minus import repair_plus_minus, underlined_plus, unplaced_in_table

# A plus as one supporting-information file sets it: ink 4.2 x 4.6 points, and
# beneath it a rule 5.5 wide (the glyph's advance) whose top is 2.3 below the ink.
_PLUS = ("+", 450.7, 670.8, 454.9, 675.4)
_RULE = (450.1, 668.1, 455.6, 668.5)


class _Path:
    def __init__(self, bounds):
        self._bounds = bounds

    def get_pos(self):
        return self._bounds


class _Page:
    def __init__(self, *rules):
        self._rules = rules

    def get_objects(self, filter=None, max_depth=None):
        assert max_depth == 1  # a nested form reports bounds in its own coordinates
        return [_Path(rule) for rule in self._rules]


def test_a_plus_with_a_rule_of_its_own_beneath_it_is_found():
    assert underlined_plus(_Page(_RULE), [_PLUS]) == frozenset({_PLUS})


def test_other_glyphs_with_a_rule_their_own_width_are_not_concluded_about():
    one = ("1", 450.7, 670.8, 454.9, 675.4)  # a numerator over its fraction bar

    assert underlined_plus(_Page(_RULE), [one]) == frozenset()


def test_rules_that_are_not_this_glyphs_own_do_not_count():
    a, b = ("a", 445.0, 670.0, 449.5, 675.4), ("b", 456.0, 670.0, 460.5, 675.4)
    cases = {
        "an underlined word": (440.0, 668.1, 470.0, 668.5),
        "a table rule": (100.0, 668.1, 500.0, 668.5),
        "a fraction bar under a+b": (444.0, 668.1, 461.5, 668.5),
        "the next line's overbar": (450.1, 662.0, 455.6, 662.4),
        "a rule above the glyph": (450.1, 676.0, 455.6, 676.4),
        "a rule beside the glyph": (455.0, 668.1, 460.5, 668.5),
        "a box, not a rule": (450.1, 664.5, 455.6, 668.5),
    }

    found = {name: underlined_plus(_Page(rule), [a, _PLUS, b]) for name, rule in cases.items()}

    assert found == dict.fromkeys(cases, frozenset())


def test_an_underline_drawn_one_segment_per_glyph_is_an_underline():
    segments = [(444.4, 668.1, 450.1, 668.5), _RULE, (455.6, 668.1, 461.1, 668.5)]

    assert underlined_plus(_Page(*segments), [_PLUS]) == frozenset()


def test_repair_needs_every_plus_in_the_region_underlined_and_counted():
    other = ("+", 420.0, 672.0, 423.0, 675.0)  # the charge on `Na+`, not underlined
    marked = frozenset({_PLUS})

    assert repair_plus_minus("0.9034 + 0.0005", [_PLUS], marked) == ("0.9034 ± 0.0005", 1, 0)
    assert repair_plus_minus("0.9034 + 0.0005", [_PLUS], frozenset()) == ("0.9034 + 0.0005", 0, 0)
    # Which `+` in the text is the underlined glyph is an alignment, not a reading.
    assert repair_plus_minus("Na+ 0.5 + 0.1", [other, _PLUS], marked) == ("Na+ 0.5 + 0.1", 0, 1)
    # The text and the region disagree about how many there are.
    assert repair_plus_minus("0.5 0.1", [_PLUS], marked) == ("0.5 0.1", 0, 1)


def test_underlined_pluses_no_cell_accounted_for_are_counted_off_the_region():
    second = ("+", 450.7, 660.6, 454.9, 665.2)
    marked = frozenset({_PLUS, second})

    # No cells at all, as MinerU and Marker tables arrive.
    assert unplaced_in_table({}, [_PLUS, second], marked) == {"repaired": 0, "unrepaired": 2}
    # One repaired in a cell, one outside every cell box.
    assert unplaced_in_table({"repaired": 1, "unrepaired": 0}, [_PLUS, second], marked) == {
        "repaired": 1, "unrepaired": 1,
    }
    # Everything accounted for: the record is left as it was.
    assert unplaced_in_table({"repaired": 2, "unrepaired": 0}, [_PLUS, second], marked) == {
        "repaired": 2, "unrepaired": 0,
    }
    assert unplaced_in_table({}, [_PLUS], frozenset()) == {}
