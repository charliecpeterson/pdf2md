"""A `±` typeset as an underlined plus.

A word processor without the character in its font draws `±` as a `+` with a rule
beneath it. The text layer then says `+`, truthfully, and so does every reader of
it: the engine emits `0.9034 + 0.0005`, a sum, where the page prints a value and
its uncertainty. No comparison against the glyph layer can see it, because the
glyph really is a plus; the minus is a path.

So this reads the path. A plus is taken for a `±` when a thin horizontal rule about
as wide as the glyph sits just beneath it and is not part of a longer line. Measured
over 163 documents (5,470 pages, 29,964 `+` glyphs) the rule fires on 60, all in the
one supporting-information file that typesets its uncertainties this way, where the
rule is 1.31-1.33 glyph widths wide and 0.51 glyph heights below the ink on every
one. Other glyphs get a rule their own width all the time -- 53 times under a `1`
in a 47-document subset -- which is why nothing here is concluded about any
character but `+`.

Only the page's own top-level objects are read. A path inside a form XObject
reports its bounds in the form's coordinates, and a repair may not rest on a
coordinate that might be somewhere else.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pypdfium2.raw as pdfium_c

from pdf2md.schema import Block, CoverageFlag, TableData

if TYPE_CHECKING:
    import pypdfium2 as pdfium

# A char as `scripts.Char` has it: (text, left, bottom, right, top) in PDF points.
Char = tuple[str, float, float, float, float]

# A rule, not a shape: at most this tall in points, and several times wider.
_RULE_MAX_HEIGHT = 1.5
_RULE_ASPECT = 3.0
# The rule against the glyph's own ink box. An underline spans the glyph's advance,
# which is wider than its ink; one much wider underlines something else too.
_RULE_WIDTH = (0.8, 2.0)
# How far below the ink the rule's top may sit, in glyph heights.
_RULE_MAX_GAP = 1.0
# How much of the glyph's width the rule may leave uncovered at either end.
_RULE_OVERHANG = 0.25
# Two rules this close in y are one line, drawn in pieces.
_SAME_LINE = 0.5


def underlined_plus(page: pdfium.PdfPage, chars: list[Char]) -> frozenset[Char]:
    """The `+` glyphs on this page drawn with a rule of their own beneath them."""
    pluses = [c for c in chars if c[0] == "+" and c[3] > c[1] and c[4] > c[2]]
    if not pluses:
        return frozenset()
    widest = max(c[3] - c[1] for c in pluses) * _RULE_WIDTH[1]
    rules = []
    for obj in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_PATH], max_depth=1):
        left, bottom, right, top = obj.get_pos()
        width, height = right - left, top - bottom
        if height <= _RULE_MAX_HEIGHT and width > _RULE_ASPECT * height and 0 < width <= widest:
            rules.append((left, bottom, right, top))
    found = set()
    for char in pluses:
        _, left, bottom, right, top = char
        width, height = right - left, top - bottom
        for rule in rules:
            rule_left, rule_bottom, rule_right, rule_top = rule
            if not 0 <= bottom - rule_top <= _RULE_MAX_GAP * height:
                continue
            if not _RULE_WIDTH[0] * width <= rule_right - rule_left <= _RULE_WIDTH[1] * width:
                continue
            if (rule_left > left + _RULE_OVERHANG * width
                    or rule_right < right - _RULE_OVERHANG * width):
                continue
            # An underlined run drawn one segment per glyph is an underline.
            continued = any(
                other != rule and abs(other[1] - rule_bottom) < _SAME_LINE
                and (abs(other[0] - rule_right) < width or abs(other[2] - rule_left) < width)
                for other in rules
            )
            if not continued:
                found.add(char)
                break
    return frozenset(found)


def repair_plus_minus(
    text: str, region: list[Char], underlined: frozenset[Char]
) -> tuple[str, int, int]:
    """`text` with its underlined pluses written as `±`, and how many were repaired
    and how many could not be.

    Repaired only where no choice is involved: every `+` in the region carries a
    rule, and the text holds exactly as many `+` as the region does. A region where
    some are underlined and some are not would need to know which `+` in the text
    is which glyph, and that is an alignment, not a reading; those are counted and
    left for a reviewer.
    """
    pluses = [c for c in region if c[0] == "+"]
    marked = sum(c in underlined for c in pluses)
    if not marked:
        return text, 0, 0
    if marked == len(pluses) == text.count("+"):
        return text.replace("+", "±"), marked, 0
    return text, 0, marked


def record_block(block: Block, region: list[Char], underlined: frozenset[Char]) -> None:
    block.text, repaired, unrepaired = repair_plus_minus(block.text, region, underlined)
    if repaired or unrepaired:
        block.extra["plus_minus"] = {"repaired": repaired, "unrepaired": unrepaired}


def unplaced_in_table(
    record: dict[str, int], region: list[Char], underlined: frozenset[Char]
) -> dict[str, int]:
    """A table's record with the underlined pluses no cell accounted for added to
    `unrepaired`.

    Cells are where a repair happens, and a table can have none to offer: MinerU
    and Marker hand back markup without positioned cells, and a glyph can sit in a
    table's region outside every cell box. Those are still a `±` the output writes
    as `+`, so they are counted off the whole region and reported."""
    seen = sum(c in underlined for c in region)
    accounted = record.get("repaired", 0) + record.get("unrepaired", 0)
    if seen <= accounted:
        return record
    return {
        "repaired": record.get("repaired", 0),
        "unrepaired": record.get("unrepaired", 0) + seen - accounted,
    }


def plus_minus_flags(blocks: list[Block], tables: list[TableData]) -> list[CoverageFlag]:
    """One review item per block or table holding a `±` that was seen and not written.

    A repaired one raises nothing: the rule is drawn on the page and the count is in
    provenance. One that was not repaired is the dangerous kind -- the output reads
    as a sum -- so it is an action, and a high one."""
    pages = {block.id: block.page for block in blocks}
    records = [(block.id, block.page, block.extra.get("plus_minus")) for block in blocks]
    records += [(table.block_id, pages.get(table.block_id, table.page), table.plus_minus)
                for table in tables]
    flags = []
    for block_id, page, record in records:
        unrepaired = (record or {}).get("unrepaired")
        if not unrepaired:
            continue
        reason = (
            f"± printed as an underlined +: {unrepaired} here are drawn with a rule "
            "beneath them and are emitted as a plain +, because they could not be "
            "matched one for one to the + in the emitted text"
        )
        flags.append(CoverageFlag(
            block_id, page, reason,
            f"> **[pdf2md: action required (high): {reason}; verify against "
            f"[source page {page}](../source.pdf#page={page})]**",
            disposition="action_required", severity="high", content_impact="high",
        ))
    return flags
