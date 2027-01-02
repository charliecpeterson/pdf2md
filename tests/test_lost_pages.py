"""A page the engine returned nothing for is marked, reviewed, and read again next time."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pypdfium2 as pdfium
import pypdfium2.raw as raw
import pytest

from pdf2md.config import Config
from pdf2md.engines.base import EngineResult
from pdf2md.lost_pages import mark_lost_pages
from pdf2md.pipeline import convert_file
from pdf2md.schema import Block, BlockType, SourceSpan

_WORDS = "one two three four five six seven eight nine ten eleven twelve"
_CONFIG = Config(
    do_formula_enrichment=False, detect_scripts=False, digitize_figures=False,
    ocr_figures=False, page_images=False,
)


def _pdf(path: Path, pages: list[str]) -> Path:
    pdf = pdfium.PdfDocument.new()
    for text in pages:
        page = pdf.new_page(612, 792)
        if text == "INK":
            box = raw.FPDFPageObj_CreateNewRect(50, 50, 400, 400)
            raw.FPDFPath_SetDrawMode(box, raw.FPDF_FILLMODE_WINDING, False)
            raw.FPDFPage_InsertObject(page, box)
        elif text:
            item = raw.FPDFPageObj_NewTextObj(pdf, b"Helvetica", 12.0)
            encoded = (text + "\x00").encode("utf-16-le")
            buffer = (raw.FPDF_WCHAR * (len(encoded) // 2)).from_buffer_copy(encoded)
            raw.FPDFText_SetText(item, buffer)
            raw.FPDFPageObj_Transform(item, 1, 0, 0, 1, 50, 700)
            raw.FPDFPage_InsertObject(page, item)
        page.gen_content()
    pdf.save(str(path))
    return path


def _result(pages, total, errors=None) -> EngineResult:
    return EngineResult(
        blocks=[Block(f"#/texts/{p}", BlockType.PARAGRAPH, f"text of page {p}", p) for p in pages],
        tables=[], figures=[],
        page_sizes={p: (612.0, 792.0) for p in range(1, total + 1)},
        engine_versions={"test": "1"},
        quality_evidence={"page_errors": errors} if errors else {},
    )


class _Engine:
    name = "test"

    def __init__(self, *results):
        self.results = list(results)
        self.calls = 0

    def convert(self, pdf_path: Path) -> EngineResult:
        self.calls += 1
        return self.results.pop(0)


def test_a_lost_page_is_marked_in_page_order_with_its_error(tmp_path):
    pdf = _pdf(tmp_path / "a.pdf", [_WORDS] * 4)
    result = _result([1, 2, 4], 4, {"3": "out of memory"})
    assert mark_lost_pages(result, pdf, "docling") == [3]
    assert [b.page for b in result.blocks] == [1, 2, 3, 4]
    assert result.blocks[2].extra["lost_page"] == (
        "docling returned nothing for this page, which holds 12 words: out of memory"
    )


def test_blank_pages_and_notices_are_not_lost_but_a_printed_image_is(tmp_path):
    pdf = _pdf(tmp_path / "a.pdf",
               [_WORDS, _WORDS, "", "This page intentionally left blank", "INK"])
    result = _result([1, 2], 5)
    assert mark_lost_pages(result, pdf, "docling") == [5]
    assert result.blocks[-1].extra["lost_page"] == (
        "docling returned nothing for this page, which holds a printed image"
    )


def test_a_paragraph_continued_overleaf_reaches_the_next_page(tmp_path):
    pdf = _pdf(tmp_path / "a.pdf", [_WORDS] * 3)
    result = _result([1, 2], 3)
    result.blocks[1].source_spans = [SourceSpan(2, None), SourceSpan(3, None)]
    assert mark_lost_pages(result, pdf, "docling") == []


def test_losing_half_the_pages_is_a_failed_run(tmp_path):
    pdf = _pdf(tmp_path / "a.pdf", [_WORDS] * 4)
    with pytest.raises(RuntimeError, match="nothing for 2 of 4 pages with content: no memory"):
        mark_lost_pages(_result([1, 2], 4, {"3": "no memory"}), pdf, "docling")


def test_a_document_with_no_content_at_all_is_left_alone(tmp_path):
    result = _result([], 2)
    assert mark_lost_pages(result, _pdf(tmp_path / "a.pdf", ["", ""]), "docling") == []
    assert result.blocks == []


def test_a_page_lost_to_an_error_is_reported_and_the_source_read_again(tmp_path, monkeypatch):
    monkeypatch.setenv("PDF2MD_OUT", str(tmp_path / "out"))
    pdf = _pdf(tmp_path / "a.pdf", [_WORDS] * 3)
    engine = _Engine(_result([1, 3], 3, {"2": "out of memory"}), _result([1, 2, 3], 3))

    first = convert_file(pdf, engine=engine, config=_CONFIG)
    flags = [(f.page, f.reason, f.severity) for f in first.coverage.flags]
    assert flags == [
        (2, "test returned nothing for this page, which holds 12 words: out of memory", "high")
    ]
    assert not first.coverage.complete
    items = json.loads((first.out_dir / "review.json").read_text())["items"]
    assert [item["page"] for item in items] == [2]

    second = convert_file(pdf, engine=engine, config=_CONFIG)
    assert (second.version, second.cached, second.coverage.flags) == (2, False, [])
    assert convert_file(pdf, engine=engine, config=_CONFIG).cached
    assert engine.calls == 2


def test_a_page_lost_without_an_error_does_not_repeat_the_read(tmp_path, monkeypatch):
    monkeypatch.setenv("PDF2MD_OUT", str(tmp_path / "out"))
    pdf = _pdf(tmp_path / "a.pdf", [_WORDS] * 3)
    engine = _Engine(_result([1, 3], 3))
    convert_file(pdf, engine=engine, config=_CONFIG)
    assert convert_file(pdf, engine=engine, config=_CONFIG).cached
    assert engine.calls == 1


def test_a_run_that_lost_most_pages_writes_no_bundle(tmp_path, monkeypatch):
    monkeypatch.setenv("PDF2MD_OUT", str(tmp_path / "out"))
    pdf = _pdf(tmp_path / "a.pdf", [_WORDS] * 3)
    result = convert_file(pdf, engine=_Engine(_result([1], 3)), config=_CONFIG)
    assert result.failed
    assert result.error == "test returned nothing for 2 of 3 pages with content: no error reported"
    assert list((tmp_path / "out").glob("*/v*")) == []


def test_docling_page_errors_reach_the_evidence():
    from pdf2md.engines.docling import _quality_evidence

    nan = float("nan")
    report = SimpleNamespace(parse_score=nan, layout_score=nan, ocr_score=nan, pages={})
    evidence = _quality_evidence(report, errors=[
        SimpleNamespace(error_message="CUDA out of memory.\n" + "x" * 200, page_no=2),
        SimpleNamespace(error_message="later", page_no=2),
        SimpleNamespace(error_message="whole file", page_no=None),
    ])
    assert evidence["page_errors"] == {"2": "CUDA out of memory. " + "x" * 70}
    assert "page_errors" not in _quality_evidence(report)
