"""The model probes must be scoreable offline without loading the models."""

import json
from pathlib import Path

import pytest

HERE = Path(__file__).parent


@pytest.fixture(autouse=True)
def scripts_path(monkeypatch):
    monkeypatch.syspath_prepend(str(HERE.parent / "scripts"))


@pytest.mark.parametrize(("tier", "note", "body"), [
    ("basic", "standalone", [0.097, 0.267, 0.901, 0.421]),
    ("flash", "nested", [0.1, 0.269, 0.9, 0.421]),
])
def test_native_mineru4_table_bounds(tier, note, body):
    import probe_mineru4 as kit

    data = json.loads((HERE / "fixtures/mineru4" / f"{tier}.json").read_text())
    result = kit.check(data)
    assert (result["tier"], result["note"], result["body"]) == (tier, note, body)
    data["is_full_document"] = False
    with pytest.raises(ValueError, match="truncated"):
        kit.check(data)


def test_table_probe_preserves_signs_and_refuses_duplicate_keys():
    from eval_scan_degradation import score_table_rows
    from probe_paddle18 import table_grid

    grid = table_grid("<fcel>Title<lcel><nl><fcel>Ion<ecel><fcel>−3.5<nl><fcel>Y<fcel>3.5")
    assert grid == [["Ion", "", "−3.5"], ["Y", "3.5"]]
    rows = [("t", i, row) for i, row in enumerate(grid)]
    truth = {"columns": ["energy"], "rows": [{"key": "Y", "values": ["-3.5"]}]}
    assert score_table_rows(rows, truth)["counts"] == {
        "agree": 0, "disagree": 1, "tool_refused": 0,
    }
    assert score_table_rows(rows + rows, truth)["counts"] == {
        "agree": 0, "disagree": 0, "tool_refused": 1,
    }


def test_book_probe_uses_distinct_evidence_within_budget(monkeypatch):
    import probe_book_evidence as books

    records = [
        {"id": str(i), "pages": [i], "text": text} for i, text in enumerate(
            ("energy energy energy", "energy energy", "energy", "spin", "state"), 1
        )
    ]
    visual = [1, 5, 4]
    assert books.select(records, "energy", "top3")[1] == [1, 2, 3]
    assert books.select(records, "energy", "visual", visual)[1] == [1, 4, 5]
    assert books.select(records, "energy", "mixed", visual)[1] == [1, 2, 5]
    text, pages, ids = books.select(records, "energy", "adjacent")
    assert pages == [1, 2, 3, 4] and ids == ["1", "2", "3", "4"]
    assert text.count("PDF pages") == 4
    monkeypatch.setattr(books, "BUDGET", books.TOKENIZER.count("PDF pages [1]\nenergy energy energy"))
    assert books.select(records, "energy", "adjacent") == (
        "PDF pages [1]\nenergy energy energy", [1], ["1"],
    )
