"""A second reading of a table flags a cell and never changes it."""

import json

import pytest

from pdf2md import table_reader, table_verify
from pdf2md.config import Config
from pdf2md.emit import emit_document
from pdf2md.run_identity import _installed_versions
from pdf2md.schema import Block, BlockType, Document, TableData
from pdf2md.structure import build_structure
from pdf2md.table_reader import TableReader, parse_reading, place_reading

ROWS = [["r", "P1", "P2"], ["0.1", "0.7524", "1.5"], ["0.2", "0.3100", "2.5"]]
REPLY = ("<fcel>r<fcel>P1<fcel>P2<nl><fcel>0.1<fcel>0.2524<fcel>1.5<nl>"
         "<fcel>0.2<fcel>0.3100<fcel>2.5<nl>")


def test_both_markups_give_rows_of_text():
    assert parse_reading("<fcel>a<ecel><fcel>2<nl><fcel>b<lcel><fcel>3<nl>") == [
        ["a", "", "2"], ["b", "", "3"],
    ]
    assert parse_reading("<table><tr><td>a</td><td>2</td></tr></table>") == [["a", "2"]]


def test_a_misread_cell_is_placed_by_the_rest_of_its_row():
    assert place_reading(ROWS, parse_reading(REPLY))[1, 1] == "0.2524"


def test_a_row_the_reading_skipped_moves_nothing():
    reading = [["0.2", "0.3100", "2.5"], ["0.3", "0.4400", "3.5"]]
    assert place_reading(ROWS, reading) == {
        (2, 0): "0.2", (2, 1): "0.3100", (2, 2): "2.5",
    }


def test_two_rows_that_fit_equally_well_place_nothing():
    rows = [["x", "1.0", "7.1"]]
    assert (0, 2) not in place_reading(rows, [["x", "1.0", "7.7"], ["x", "1.0", "8.1"]])


def _serve(monkeypatch, content, finish="stop"):
    sent = []

    def request(url, payload=None, timeout=0):
        if url.endswith("/models"):
            return {"data": [{"id": "reader-1"}]}
        sent.append(payload)
        return {"choices": [{"message": {"content": content}, "finish_reason": finish}]}

    monkeypatch.setattr(table_reader, "_request", request)
    return sent


def _evidence(tmp_path, reader):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "t.png").write_bytes(b"crop")
    (tmp_path / "data" / "tables").mkdir(parents=True)
    block = Block("#/t", BlockType.TABLE, "", 1, extra={"crop_path": "assets/t.png"})
    table = TableData(block.id, 1, None, "", json_path="data/tables/t.json")
    table_verify.write_cell_evidence(
        [table], {block.id: ROWS}, {block.id: block}, tmp_path, table_reader=reader
    )
    lines = (tmp_path / table.cell_evidence_path).read_text().splitlines()
    return {(r["source_row"], r["source_column"]): r for r in map(json.loads, lines)}


def test_a_disagreement_is_recorded_and_the_engine_value_kept(tmp_path, monkeypatch):
    sent = _serve(monkeypatch, REPLY)
    cells = _evidence(tmp_path, TableReader("http://host/v1/"))
    keys = ("reader", "reader_value", "reader_outcome", "best_value", "confidence")
    assert tuple(cells[1, 1][k] for k in keys) == (
        "reader-1", "0.2524", "disagree", "0.7524", "low",
    )
    assert tuple(cells[2, 1][k] for k in keys) == (
        "reader-1", "0.3100", "agree", "0.3100", "high",
    )
    assert sent[0]["model"] == "reader-1" and sent[0]["skip_special_tokens"] is False


@pytest.mark.parametrize("content, finish, reason", [
    (REPLY, "length", "reading_truncated"),
    ("<fcel>something else<nl>", "stop", "grid_alignment_failed"),
])
def test_a_reading_that_cannot_be_used_is_a_refusal(tmp_path, monkeypatch, content, finish, reason):
    _serve(monkeypatch, content, finish)
    cell = _evidence(tmp_path, TableReader("http://host/v1"))[1, 1]
    assert (cell["reader_outcome"], cell["reader_refusal_reason"]) == ("reader_refused", reason)


def test_a_server_that_died_costs_the_comparison_and_not_the_bundle(tmp_path, monkeypatch):
    def down(*_, **__):
        raise OSError("connection refused")

    monkeypatch.setattr(table_reader, "_request", down)
    cell = _evidence(tmp_path, TableReader("http://host/v1"))[1, 1]
    assert (cell["best_value"], cell["reader_refusal_reason"]) == ("0.7524", "reader_unavailable")


def test_a_missing_server_stops_the_run_before_the_parse(monkeypatch):
    def down(*_, **__):
        raise OSError("connection refused")

    monkeypatch.setattr(table_reader, "_request", down)
    with pytest.raises(RuntimeError, match="no table reader answers at http://host/v1"):
        _installed_versions(Config(table_reader_url="http://host/v1"), None)


def test_only_one_table_reader_can_be_chosen():
    with pytest.raises(ValueError, match="choose one table reader"):
        Config(table_ocr_executable="tesseract", table_reader_url="http://host/v1")


def test_the_warning_beside_the_table_names_the_cell(tmp_path, monkeypatch):
    _serve(monkeypatch, REPLY)
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "t.png").write_bytes(b"crop")
    block = Block("#/t", BlockType.TABLE, "", 1,
                  extra={"crop_path": "assets/t.png", "ocr": True})
    gfm = "\n".join("| " + " | ".join(row) + " |" for row in
                    [ROWS[0], ["---"] * 3, *ROWS[1:]])
    table = TableData(block.id, 1, None, gfm)
    structure = build_structure([block], None, title="Doc", page_count=1)
    doc = Document("a" * 64, "/source.pdf", "a" * 64, 1, 1, structure.root,
                   blocks=[block], tables=[table])

    files, flags = emit_document(doc, structure, tmp_path, {"title": "Doc"}, {},
                                 table_reader_url="http://host/v1")

    named = "1 cell: row `0.1`, column 2: `0.7524` or `0.2524`"
    markdown = files[0].read_text()
    assert f">\n> A second reading differs in {named}\n\n![table](assets/t.png)" in markdown
    assert "| 0.1 | 0.7524 | 1.5 |" in markdown
    assert [(f.reason, f.severity) for f in flags] == [
        (f"table candidate unverified; a second reading differs in {named}", "high"),
    ]
