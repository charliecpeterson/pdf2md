"""Rows read back out of a spanning table's HTML."""

from __future__ import annotations

import csv
import json

from pdf2md.enrich import _rendered_rows
from pdf2md.schema import Block, BlockType, Document, TableData
from pdf2md.structure import build_structure
from pdf2md.table_artifacts import write_table_artifacts
from pdf2md.table_grid import grid_findings
from pdf2md.tables import html_rows, table_rows

# A two-level header (one colspan), a row label covering two rows (one rowspan),
# and a sub-heading across the value columns in the middle of the body.
_SPANNING = (
    "<table><tbody>"
    "<tr><th></th><th></th><th colspan=\"2\">D(Am)</th></tr>"
    "<tr><th>Ligand</th><th>Acid</th><th>0.1 M</th><th>1.0 M</th></tr>"
    "<tr><td rowspan=\"2\">L<sub>1</sub></td><td>HNO<sub>3</sub></td><td>0.52</td><td>4.1</td></tr>"
    "<tr><td>HCl</td><td>0.07</td><td>0.9</td></tr>"
    "<tr><td></td><td colspan=\"3\">T = 323 K</td></tr>"
    "<tr><td>L<sub>2</sub></td><td>HNO<sub>3</sub></td><td>&lt; 0.01</td><td>a|b</td></tr>"
    "</tbody></table>"
)

_ROWS = [
    ["", "", "D(Am)", "D(Am)"],
    ["Ligand", "Acid", "0.1 M", "1.0 M"],
    ["L<sub>1</sub>", "HNO<sub>3</sub>", "0.52", "4.1"],
    ["L<sub>1</sub>", "HCl", "0.07", "0.9"],
    ["", "T = 323 K", "T = 323 K", "T = 323 K"],
    ["L<sub>2</sub>", "HNO<sub>3</sub>", "< 0.01", "a|b"],
]

_SPANS = [
    {"row": 0, "col": 2, "row_span": 1, "col_span": 2},
    {"row": 2, "col": 0, "row_span": 2, "col_span": 1},
    {"row": 4, "col": 1, "row_span": 1, "col_span": 3},
]


def test_html_rows_expands_spans_into_a_rectangular_grid():
    """Every row is as wide as the table, so a value sits under its own header on
    the rows a rowspan reaches; `HCl` is in the acid column, not the ligand one."""
    rows, spans = html_rows(_SPANNING)

    assert rows == _ROWS
    assert spans == _SPANS


def test_a_table_with_gfm_is_read_from_its_gfm():
    table = TableData("#/t", 1, None, gfm="| a | b |\n|---|---|\n| 1 | 2 |", html=_SPANNING,
                      has_spanning_cells=True)

    assert table_rows(table) == ([["a", "b"], ["1", "2"]], [])


def test_a_spanning_table_without_gfm_gets_rows_and_a_csv(tmp_path):
    """`enrich` leaves a rebuilt spanning table with HTML and no GFM. Reading rows
    from GFM alone wrote `"rows": []` and no CSV for it, with the cells sitting
    correct in the HTML beside them."""
    block = Block("#/tables/0", BlockType.TABLE, "", 1)
    table = TableData(block.id, 1, None, gfm="", html=_SPANNING, has_spanning_cells=True)
    structure = build_structure([block], None, title="Doc", page_count=1)
    doc = Document("a" * 64, "/source.pdf", "a" * 64, 1, 1, structure.root,
                   blocks=[block], tables=[table])

    write_table_artifacts(doc, tmp_path)

    record = json.loads((tmp_path / "data/tables/tables_0.json").read_text())
    assert record["rows"] == _ROWS
    assert record["expanded_spans"] == _SPANS
    assert record["csv"] == "data/tables/tables_0.csv"
    with (tmp_path / record["csv"]).open(newline="") as stream:
        assert list(csv.reader(stream)) == _ROWS
    # The HTML stays the rendered form.
    assert record["candidate"] == "data/tables/tables_0.html"
    assert (tmp_path / "data/tables/tables_0.cells.jsonl").is_file()


def test_rows_from_gfm_record_no_expanded_spans(tmp_path):
    block = Block("#/tables/0", BlockType.TABLE, "", 1)
    table = TableData(block.id, 1, None, gfm="| a | b |\n|---|---|\n| 1 | 2 |")
    structure = build_structure([block], None, title="Doc", page_count=1)
    doc = Document("a" * 64, "/source.pdf", "a" * 64, 1, 1, structure.root,
                   blocks=[block], tables=[table])

    write_table_artifacts(doc, tmp_path)

    record = json.loads((tmp_path / "data/tables/tables_0.json").read_text())
    assert record["rows"] == [["a", "b"], ["1", "2"]]
    assert "expanded_spans" not in record


def test_the_audit_reads_a_spanning_table_with_its_columns_aligned():
    """Read one `<tr>` at a time, the sub-heading row is `['', 'T = 323 K']`:
    one value in a non-leading column and nothing else, which is exactly what
    `shifted_values` looks for."""
    table = TableData("#/t", 1, None, gfm="", html=_SPANNING, has_spanning_cells=True)

    rows = _rendered_rows(table)

    assert {len(row) for row in rows} == {4}
    assert [f.kind for f in grid_findings(rows[0], rows[1:])] == []
