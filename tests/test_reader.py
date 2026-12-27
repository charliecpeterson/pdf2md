"""An offline reading view must preserve source access without running PDF content."""

import json

from pdf2md.reader import write_reader


def test_reader_preserves_chapters_math_tables_and_old_inspection_crops(tmp_path):
    table = tmp_path / "data/tables/a.json"
    table.parent.mkdir(parents=True)
    table.write_text('{"source_crop":"assets/check.png"}')
    manifest = {
        "document": {"title": "A & B", "pages": 2},
        "read": {"markdown": ["index.md", "01.md", "02.md"]},
        "representations": {"tables": [{"block_id": "a", "json": "data/tables/a.json"}]},
        "review": [dict(page=2, disposition="action_required", reason="A < B", block_id="a")],
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    (tmp_path / "01.md").write_text(
        "---\ninternal: metadata\n---\n<!-- page 1 -->\n# Intro\n\n$$\nx^2\n$$\n"
        "\n<script>alert(1)</script>\n\n![bad](https://example.org/1.png)\n"
        "\n[escape](file:///x)\n\n![plot](assets/plot.png)\n"
    )
    (tmp_path / "02.md").write_text(
        '<!-- page 2 -->\n# Results\n\n<table><tr><th colspan="2">H<sub>2</sub></th>'
        '<td><img src="file:///x" onerror="evil()"></td></tr></table>'
    )
    html = write_reader(tmp_path).read_text()
    assert "internal: metadata" not in html and "A &amp; B" in html
    assert '<script' not in html and 'src="file:' not in html and "https://" not in html
    assert 'href="file:' not in html and 'src="assets/plot.png"' in html
    assert '<math ' in html and '<pre>x^2</pre>' in html
    assert 'colspan="2">H<sub>2</sub>' in html
    assert 'href="#page-2">p2 · A &lt; B' in html
    assert 'href="#heading-1">Results' in html
    assert 'href="../source.pdf#page=2"' in html and 'src="assets/check.png"' in html
    assert write_reader(tmp_path).read_text() == html


def test_unmarked_pages_have_pdf_fallbacks_and_review_targets(tmp_path):
    (tmp_path / "document.md").write_text("<!-- page 1 -->\nText\n<!-- page 3 -->\nMore")
    (tmp_path / "manifest.json").write_text(json.dumps({
        "document": {"title": "Book", "pages": 3},
        "read": {"markdown": ["document.md"]},
        "representations": {"tables": []},
        "review": [dict(page=i, disposition="action_required", block_id=str(i), reason="check")
                   for i in (1, 2)],
    }))
    html = write_reader(tmp_path).read_text()
    assert "Pages without a Markdown marker · 1" in html
    assert 'href="#page-2">Next check' in html
    assert '<a id="page-2" href="../source.pdf#page=2">Open PDF page 2' in html
    assert 'href="../source.pdf#page=2">p2 · check' in html
    assert '<section id="page-2"' not in html


def test_decimal_warning_names_only_affected_cells(tmp_path):
    path = tmp_path / "data/tables/t.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({
        "rows": [["Ion", "Energy"], ["Eu", "1.2"], ["Y", "13"]],
        "grid_audit": {"findings": [{"kind": "decimal_separator_lost", "cells": [[2, 1]]}]},
    }))
    (tmp_path / "document.md").write_text("<!-- page 1 -->\n# Table")
    (tmp_path / "manifest.json").write_text(json.dumps({
        "document": {"title": "Data", "pages": 1},
        "read": {"markdown": ["document.md"]},
        "representations": {"tables": [
            dict(block_id="t", page=1, json="data/tables/t.json", source_crop="assets/t.png")
        ]},
        "review": [dict(page=1, disposition="action_required", block_id="t",
                        reason="table structure: decimal_separator_lost")],
    }))
    html = write_reader(tmp_path).read_text()
    assert html.count("Possible missing decimal separators in Y 13 (column 2)") == 2
    assert "Eu 1.2" not in html
