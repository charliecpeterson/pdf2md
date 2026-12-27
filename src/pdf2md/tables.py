"""Table markup. `render_table` picks the right serialization of an already-built
table; `build_html`/`build_gfm` assemble markup from a neutral cell grid (used when
the engine adapter rebuilds a table to inject sub/superscripts). Cell text is final
by the time it reaches the builders — the adapter handles escaping and scripts."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from html.parser import HTMLParser
from itertools import groupby

from pdf2md.schema import TableData


@dataclass
class GridCell:
    text: str  # already escaped and script-annotated by the caller
    row: int
    col: int
    row_span: int = 1
    col_span: int = 1
    header: bool = False


@dataclass(frozen=True)
class RepeatedPanelLayout:
    starts: tuple[int, ...]
    width: int
    titles: tuple[str, ...]
    columns: tuple[tuple[str, ...], ...]
    widths: tuple[int, ...] = ()
    title_cells: tuple[tuple[str, ...], ...] = ()

    def panel_width(self, index: int) -> int:
        return self.widths[index] if self.widths else self.width


class _HTMLTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._table: list[list[str]] | None = None
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self._table = []
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in {"td", "th"} and self._row is not None:
            self._cell = []

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in {"td", "th"} and self._cell is not None and self._row is not None:
            self._row.append("".join(self._cell))
            self._cell = None
        elif tag == "tr" and self._row is not None and self._table is not None:
            self._table.append(self._row)
            self._row = None
        elif tag == "table" and self._table is not None:
            if self._table:
                self.tables.append(self._table)
            self._table = None


def html_tables(html: str) -> list[list[list[str]]]:
    parser = _HTMLTableParser()
    parser.feed(html)
    return parser.tables


def render_table(table: TableData) -> str:
    if table.has_spanning_cells and table.html:
        return table.html
    return _strip_caption(table.gfm)


# A table typeset as repeated side-by-side panels has one grid per panel, and
# reading it as a single wide grid puts a nickel row and a rare-earth row on the
# same line. The split already existed as a side artifact; this is what makes the
# panels what a reader reaches first.
_MIN_PANEL_ROWS = 2


def panel_tables(table: TableData) -> str | None:
    """Per-panel grids for a table set as repeated panels, or None.

    Returns None whenever the split is not clearly better than the merged grid --
    fewer than two panels, or a panel too thin to be a table on its own -- because
    a wrong split is worse than a wide one.
    """
    if table.has_spanning_cells or not (table.gfm or "").strip():
        return None
    rows = gfm_rows(_strip_caption(table.gfm))
    if len(rows) < 2:
        return None
    panels, _ = split_repeated_panels(rows)
    usable = [p for p in panels if len(p["rows"]) >= _MIN_PANEL_ROWS]
    if len(usable) < 2 or len(usable) != len(panels):
        return None
    # Panels repeat a *header*, so the repeated row has to be the grid's own first
    # row. Without this an Atkins substituent table split on a data row where `H`
    # happened to recur across every column: it discarded the four rows above the
    # match and emitted two-row "panels" titled `CH3` and `H`, which is a real
    # table turned into nonsense.
    if any(p["source_data_start"] > 1 for p in usable):
        return None

    out = []
    for index, panel in enumerate(usable, start=1):
        columns = [str(c).strip() for c in panel["columns"]]
        body = [[str(c).strip() for c in row] for row in panel["rows"]]
        width = max([len(columns)] + [len(r) for r in body])
        columns += [""] * (width - len(columns))
        cells = [
            GridCell(text, r, c, 1, 1, False)
            for r, row in enumerate([columns] + body)
            for c, text in enumerate(row + [""] * (width - len(row)))
        ]
        title = str(panel["title"]).strip()
        heading = f"*panel {index}{f' — {title}' if title else ''}*"
        out.append(f"{heading}\n\n{build_gfm(cells, len(body) + 1, width)}")
    unplaced = _unplaced_panel_rows(usable)
    return "\n\n".join(out + unplaced)


def _unplaced_panel_rows(panels: list[dict[str, object]]) -> list[str]:
    """The rows the split declined to assign, published rather than dropped.

    `split_repeated_panels` refuses a row whose panel it cannot determine -- a
    trailing blank where the neighbouring panel has a value, a row key shifted
    across the boundary -- which is the right call, and the emitter then rendered
    only `panel["rows"]` and lost them. On one 118-element table of
    polarizabilities that was 22 printed numbers gone from the readable grid with
    no marker, among them `53 | I | 32.90(10) | 4.2049(18)`, while the audit
    caught it only because whole-document conservation noticed the tokens
    vanish. 4 of 18 panel tables corpus-wide refuse at least one row.

    They are not folded back into a panel: the split declined for a reason, and
    guessing here would put a value under the wrong element."""
    rows = [
        (index, refusal)
        for index, panel in enumerate(panels, start=1)
        for refusal in panel["refused_rows"]
    ]
    if not rows:
        return []
    rows.sort(key=lambda item: (item[1]["source_row"], item[0]))
    # An empty header, though GFM demands the row: repeating the panel's column
    # names a third time adds words the source page printed twice, and the merged
    # grid holds one header row for both panels. The marker says whose columns
    # these are.
    width = max(
        [len(panels[0]["columns"])] + [len(refusal["cells"]) for _, refusal in rows]
    )
    header = [""] * width
    body = [
        [str(c).strip() for c in refusal["cells"]]
        + [""] * (width - len(refusal["cells"]))
        for _, refusal in rows
    ]
    cells = [
        GridCell(text, r, c, 1, 1, False)
        for r, row in enumerate([header] + body)
        for c, text in enumerate(row)
    ]
    # The panel each row came from and the reason it was refused ride in the
    # marker, not in extra columns. Conservation strips a marker and counts what
    # is beside it, so a `why` column would trade a silent loss for pdf2md's own
    # words reported as content the page never printed.
    why = ", ".join(
        f"{count} {reason}"
        for reason, count in sorted(Counter(r["reason"] for _, r in rows).items())
    )
    from_panels = ", ".join(str(index) for index in sorted({index for index, _ in rows}))
    return [
        f"> **[pdf2md: the panel split could not place {len(rows)} printed row(s) "
        f"({why}; from panel {from_panels}); they are listed below in the panels' "
        "own columns, unassigned, and the merged grid in the table artifact holds "
        "them in their printed places]**"
        "\n\n" + build_gfm(cells, len(body) + 1, width)
    ]


def table_has_content(table: TableData) -> bool:
    return bool((table.gfm or "").strip() or table.html or table.preformatted)


def build_html(cells: list[GridCell], nrows: int, ncols: int) -> str:
    grid = {(c.row, c.col): c for c in cells}
    covered = {
        (r, col)
        for c in cells
        for r in range(c.row, c.row + c.row_span)
        for col in range(c.col, c.col + c.col_span)
        if (r, col) != (c.row, c.col)
    }
    rows = []
    for r in range(nrows):
        out = []
        for col in range(ncols):
            if (r, col) in covered:
                continue
            c = grid.get((r, col))
            if c is None:
                out.append("<td></td>")
                continue
            attr = (f' rowspan="{c.row_span}"' if c.row_span > 1 else "") + (
                f' colspan="{c.col_span}"' if c.col_span > 1 else ""
            )
            tag = "th" if c.header else "td"
            out.append(f"<{tag}{attr}>{c.text}</{tag}>")
        rows.append("<tr>" + "".join(out) + "</tr>")
    return "<table><tbody>" + "".join(rows) + "</tbody></table>"


def build_gfm(cells: list[GridCell], nrows: int, ncols: int) -> str:
    if not nrows or not ncols:
        return ""
    grid = {(c.row, c.col): c for c in cells}

    def text_at(r: int, col: int) -> str:
        c = grid.get((r, col))
        return c.text if c else ""

    # GFM has exactly one header row; use the last of the leading all-header rows
    # rather than blindly assuming row 0.
    header_row = 0
    for r in range(nrows):
        if any((grid.get((r, col)) or GridCell("", r, col)).header for col in range(ncols)):
            header_row = r
        else:
            break
    head = "| " + " | ".join(text_at(header_row, col) for col in range(ncols)) + " |"
    sep = "|" + "|".join(["---"] * ncols) + "|"
    body = [
        "| " + " | ".join(text_at(r, col) for col in range(ncols)) + " |"
        for r in range(nrows)
        if r != header_row
    ]
    return "\n".join([head, sep, *body])


_SEPARATOR_CELL = re.compile(r"^:?-+:?$")
_UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")


def compact_gfm(gfm: str) -> str:
    """Strip the column padding a serializer adds to line a GFM table up, and write it as `build_gfm` does.

    Docling's markdown export pads every cell to its column's widest entry, so one long cell makes the separator row
    hundreds of dashes. Spaces cost nothing, but the lexical passage tokenizer counts every punctuation character, so a
    padded separator read as a 1,200-token header: 63 tables in one week were reported as having a header over the
    512-token budget, each then lost its repeated column header, and one 4,511-page book aborted. Non-table lines
    (a caption above the table) pass through untouched; alignment colons survive.
    """
    out: list[str] = []
    for line in gfm.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            out.append(line)
            continue
        body = stripped[1:]
        if body.endswith("|") and not body.endswith("\\|"):
            body = body[:-1]
        cells = [cell.strip() for cell in _UNESCAPED_PIPE.split(body)]
        if cells and all(_SEPARATOR_CELL.match(cell) for cell in cells):
            marks = [("::" if c.startswith(":") and c.endswith(":") and len(c) > 1 else c[:1] + c[-1:]) for c in cells]
            out.append("|" + "|".join(
                (":---:" if m == "::" else ":---" if m.startswith(":") else "---:" if m.endswith(":") else "---")
                for m in marks
            ) + "|")
        else:
            out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def _strip_caption(gfm: str) -> str:
    lines = gfm.splitlines()
    start = next((i for i, ln in enumerate(lines) if ln.lstrip().startswith("|")), 0)
    return "\n".join(lines[start:]).strip()


def gfm_rows(gfm: str) -> list[list[str]]:
    """Return the printed cell strings from a GFM table, excluding its separator row."""
    rows: list[list[str]] = []
    for line in _strip_caption(gfm).splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        body = stripped[1:-1] if stripped.endswith("|") else stripped[1:]
        cells = [cell.strip().replace(r"\|", "|") for cell in re.split(r"(?<!\\)\|", body)]
        compact = [cell.replace(" ", "") for cell in cells]
        if cells and all(re.fullmatch(r":?-{3,}:?", cell) for cell in compact):
            continue
        rows.append(cells)
    return rows


def split_repeated_panels(
    rows: list[list[str]],
    previous: RepeatedPanelLayout | None = None,
) -> tuple[list[dict[str, object]], RepeatedPanelLayout | None]:
    """Split repeated schemas while preserving each panel's independent source rows."""
    layout = None
    data_start = 0
    for row_index, row in enumerate(rows):
        positions: dict[str, list[int]] = defaultdict(list)
        for column, cell in enumerate(row):
            key = " ".join(cell.lower().split())
            if key and any(character.isalpha() for character in key):
                positions[key].append(column)
        for starts in positions.values():
            if len(starts) < 2 or starts[0] != 0:
                continue
            widths = [right - left for left, right in zip(starts, starts[1:])]
            widths.append(len(row) - starts[-1])
            if min(widths) < 2:
                continue
            title_row = rows[row_index - 1] if row_index else []
            title_cells = tuple(
                tuple(title_row[start:start + widths[index]])
                for index, start in enumerate(starts)
            )
            titles = tuple(
                title_row[start].strip() if start < len(title_row) else ""
                for start in starts
            )
            columns = tuple(
                tuple(row[start:start + widths[index]])
                for index, start in enumerate(starts)
            )
            layout = RepeatedPanelLayout(
                tuple(starts), widths[0], titles, columns, tuple(widths), title_cells
            )
            data_start = row_index + 1
            break
        if layout is not None:
            break

    if layout is None:
        layout = previous
        expected_width = sum(layout.widths) if layout and layout.widths else (
            layout.width * len(layout.starts) if layout else 0
        )
        if layout is None or any(len(row) != expected_width for row in rows):
            return [], previous

    panel_rows: list[list[list[str]]] = [[] for _ in layout.starts]
    source_rows: list[list[int]] = [[] for _ in layout.starts]
    refused_rows: list[list[dict[str, object]]] = [[] for _ in layout.starts]
    boundary_refusals = _shifted_panel_rows(rows[data_start:], layout, data_start)
    for source_row, row in enumerate(rows[data_start:], start=data_start):
        slices = [
            row[start:start + layout.panel_width(panel_index)]
            for panel_index, start in enumerate(layout.starts)
        ]
        populated = [any(cell.strip() for cell in cells) for cells in slices]
        row_boundary_refusals = boundary_refusals.get(source_row, {})
        has_complete_tail = any(
            cells and cells[-1].strip()
            for cells, present in zip(slices, populated)
            if present
        )
        for panel_index, cells in enumerate(slices):
            if not populated[panel_index]:
                continue
            reason = row_boundary_refusals.get(panel_index)
            width = layout.panel_width(panel_index)
            if reason is None and len(cells) < width:
                reason = "short_panel_row"
            if (
                reason is None
                and has_complete_tail
                and cells
                and not cells[-1].strip()
                and any(cell.strip() for cell in cells[1:-1])
            ):
                reason = "ambiguous_trailing_blank"
            if reason is not None:
                refused_rows[panel_index].append({
                    "source_row": source_row,
                    "reason": reason,
                    "cells": cells,
                })
                continue
            panel_rows[panel_index].append(cells)
            source_rows[panel_index].append(source_row)

    panels = []
    for panel_index, start in enumerate(layout.starts):
        panels.append({
            "title": layout.titles[panel_index],
            "columns": list(layout.columns[panel_index]),
            "rows": panel_rows[panel_index],
            "source_rows": source_rows[panel_index],
            "refused_rows": refused_rows[panel_index],
            "title_cells": (
                list(layout.title_cells[panel_index]) if layout.title_cells else []
            ),
            "source_start": start,
            "source_data_start": data_start,
        })
    return panels, layout


def _shifted_panel_rows(
    rows: list[list[str]], layout: RepeatedPanelLayout, data_start: int
) -> dict[int, dict[int, str]]:
    """Find persistent or unambiguous row-key shifts at repeated-panel boundaries."""
    if len(layout.starts) < 2:
        return {}
    states: dict[tuple[int, int], str] = {}
    for offset, row in enumerate(rows):
        if not row:
            continue
        anchor = row[layout.starts[0]].strip()
        if not anchor or sum(cell.strip() == anchor for cell in row) < 2:
            continue
        for boundary, start in enumerate(layout.starts[1:], start=1):
            if start <= 0 or start - 1 >= len(row) or row[start - 1].strip() != anchor:
                continue
            expected = row[start].strip() if start < len(row) else ""
            states[offset, boundary] = "duplicate" if expected == anchor else "shifted"

    refusals: dict[int, dict[int, str]] = {}
    for (offset, boundary), state in states.items():
        if state == "duplicate" and not any(
            states.get((neighbor, boundary)) == "shifted"
            for neighbor in (offset - 1, offset + 1)
        ):
            continue
        refusals[data_start + offset] = {
            panel_index: "ambiguous_shifted_panel_boundary"
            for panel_index in range(boundary - 1, len(layout.starts))
        }
    return refusals


# A cell holding mathematics: MinerU spells it <eq>, Marker <math>. Both carry
# LaTeX that has to keep its delimiters or the cell reads as prose.
_CELL_MATH = {"eq", "math"}


def _span(value: str | None) -> int:
    """A span attribute as a positive integer. Marker has emitted markup inside the value (`3<br style=...`), and one
    bad cell must not fail the whole conversion, so take the leading digits and fall back to a single cell."""
    match = re.match(r"\s*(\d+)", value or "")
    return max(1, int(match.group(1))) if match else 1


# The inline markup a GFM cell carries as literal text, so a cell read back out of
# HTML says the same thing as the same cell read out of GFM.
_CELL_SCRIPTS = {"sub", "sup"}


class _SpanningTableParser(HTMLParser):
    def __init__(self, keep_scripts: bool = False) -> None:
        super().__init__()
        self.rows: list[list[tuple[str, int, int, bool]]] = []
        self._row: list[tuple[str, int, int, bool]] | None = None
        self._text: list[str] | None = None
        self._row_span = 1
        self._col_span = 1
        self._header = False
        self._keep_scripts = keep_scripts

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self._row = []
        elif tag in {"td", "th"} and self._row is not None:
            values = dict(attrs)
            self._text = []
            self._row_span = _span(values.get("rowspan"))
            self._col_span = _span(values.get("colspan"))
            self._header = tag == "th"
        elif tag in _CELL_MATH and self._text is not None:
            self._text.append("$")
        elif tag in _CELL_SCRIPTS and self._keep_scripts and self._text is not None:
            self._text.append(f"<{tag}>")

    def handle_data(self, data: str) -> None:
        if self._text is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in _CELL_MATH and self._text is not None:
            self._text.append("$")
        elif tag in _CELL_SCRIPTS and self._keep_scripts and self._text is not None:
            self._text.append(f"</{tag}>")
        elif tag in {"td", "th"} and self._text is not None and self._row is not None:
            text = " ".join("".join(self._text).split()).replace("|", r"\|")
            self._row.append((text, self._row_span, self._col_span, self._header))
            self._text = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None


def _html_grid(html: str, keep_scripts: bool = False) -> tuple[list[GridCell], int, int]:
    """The cells of a table's HTML at their grid positions, with the grid's size.

    Spans are resolved by walking an occupancy set, because a rowspan pushes later
    cells right on the rows it covers."""
    parser = _SpanningTableParser(keep_scripts)
    parser.feed(html)
    occupied: set[tuple[int, int]] = set()
    cells: list[GridCell] = []
    max_col = 0
    for row, source_cells in enumerate(parser.rows):
        col = 0
        for text, row_span, col_span, header in source_cells:
            while (row, col) in occupied:
                col += 1
            cells.append(GridCell(text, row, col, row_span, col_span, header))
            for covered_row in range(row, row + row_span):
                for covered_col in range(col, col + col_span):
                    if (covered_row, covered_col) != (row, col):
                        occupied.add((covered_row, covered_col))
            col += col_span
        max_col = max(max_col, col)
    return cells, len(parser.rows), max_col


def html_to_gfm(html: str) -> tuple[str, bool]:
    """Render an engine's table HTML as GFM, and say whether any cell spans.

    Shared by every adapter whose engine hands back a table as markup rather than
    positioned cells (MinerU, Marker).
    """
    cells, nrows, ncols = _html_grid(html)
    spanning = any(cell.row_span > 1 or cell.col_span > 1 for cell in cells)
    return build_gfm(cells, nrows, ncols), spanning


def html_header_depth(html: str) -> int:
    """Leading column headers, excluding row labels even if every label is a th."""
    cells, nrows, ncols = _html_grid(html)
    depth = 0
    for index, group in groupby(cells, key=lambda c: c.row):
        row = list(group)
        if index != depth:
            break
        # Some tables put the common scale in one spanning cell below the headings.
        if depth and len(row) == 1 and row[0].col_span == ncols and ncols > 1:
            depth += 1
            break
        columns = [c for c in row if c.col + c.col_span > 1 and c.text.strip()]
        if not columns or not all(c.header for c in columns):
            break
        depth += 1
    return depth if depth < nrows else 0


def html_rows(html: str) -> tuple[list[list[str]], list[dict[str, int]]]:
    """A table's HTML as a rectangular grid of cell strings, and the spans in it.

    A spanning cell's text is written at every position it covers, which is what
    Docling's own Markdown export does with the same table, so a spanning table's
    rows read the same whether or not `enrich` rebuilt it. The second value lists
    each span at its top-left position: it is what tells a repeat written here from
    one the page printed. Rows keep the HTML's order, header rows first.

    `html_tables` is not this: it returns the cells each `<tr>` holds and nothing
    for the ones a span covers, so a column sits under a different header on every
    row a rowspan reaches.
    """
    cells, nrows, ncols = _html_grid(html, keep_scripts=True)
    grid = [[""] * ncols for _ in range(nrows)]
    spans = []
    for cell in cells:
        # `_SpanningTableParser` escapes the pipe for GFM; rows are not GFM.
        text = cell.text.replace(r"\|", "|")
        for row in range(cell.row, min(cell.row + cell.row_span, nrows)):
            for col in range(cell.col, cell.col + cell.col_span):
                grid[row][col] = text
        if cell.row_span > 1 or cell.col_span > 1:
            spans.append({"row": cell.row, "col": cell.col,
                          "row_span": cell.row_span, "col_span": cell.col_span})
    return grid, spans


def table_rows(table: TableData) -> tuple[list[list[str]], list[dict[str, int]]]:
    """The table's cells as rows, whichever markup it ships in, and any spans that
    were expanded to make them.

    GFM is read first because it is what most tables have. A spanning table that
    `enrich` rebuilt has only HTML -- GFM cannot express a span -- and reading rows
    from GFM alone left it with no rows, no CSV and no cell evidence while its cells
    sat correct in the HTML."""
    if (table.gfm or "").strip():
        return gfm_rows(table.gfm), []
    return html_rows(table.html) if table.html else ([], [])
