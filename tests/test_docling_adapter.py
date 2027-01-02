"""The docling adapter's pure translation — the cell-bbox coordinate flip, caption
bbox, and label→BlockType map — is the highest-churn code and the only load-bearing
logic the fast suite didn't cover. These helpers don't import docling at module level,
so they're testable with duck-typed fakes, no real Docling. They pin the contracts
documented in docs/gotchas/engines-and-scans.md (table-cell bboxes are TOPLEFT and must flip)."""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from pdf2md.crops import _table_crops
from pdf2md.engines import docling as docling_adapter
from pdf2md.engines.docling import (
    _LABEL_MAP,
    DoclingEngine,
    _caption_bbox,
    _cell_bbox,
    _label_value,
    _quality_evidence,
    missing_cuda_python_headers,
)
from pdf2md.enrich import enrich_tables
from pdf2md.render_block import _render_block
from pdf2md.schema import BBox, Block, BlockType, CoverageStatus, FigureRef, TableData


class _Origin:
    def __init__(self, name: str) -> None:
        self.name = name


class _BBox:
    def __init__(self, left, top, right, bot, origin) -> None:
        self.l, self.t, self.r, self.b = left, top, right, bot  # docling bbox attr names
        self.coord_origin = _Origin(origin)


class _Cell:
    def __init__(self, bbox) -> None:
        self.bbox = bbox


def test_cell_bbox_topleft_is_flipped_to_bottomleft():
    # TOPLEFT cell (t < b) on an 800-tall page -> bottom-left (y0 > y1) so enrich's
    # glyph lookups land on the cell, not the mirror-image region.
    bb = _cell_bbox(_Cell(_BBox(10, 100, 50, 120, "TOPLEFT")), page_height=800)
    assert (bb.x0, bb.x1) == (10, 50)
    assert bb.y0 == 700 and bb.y1 == 680  # 800-100, 800-120 -> y0 > y1


def test_cell_bbox_bottomleft_passthrough():
    bb = _cell_bbox(_Cell(_BBox(10, 120, 50, 100, "BOTTOMLEFT")), page_height=800)
    assert (bb.x0, bb.y0, bb.x1, bb.y1) == (10, 120, 50, 100)


def test_cell_bbox_none_and_no_page_height():
    assert _cell_bbox(_Cell(None), 800) is None
    # no page height -> can't flip a TOPLEFT bbox, pass it through unchanged
    bb = _cell_bbox(_Cell(_BBox(10, 100, 50, 120, "TOPLEFT")), page_height=None)
    assert bb.y0 == 100 and bb.y1 == 120


def test_label_map_contracts():
    # A regression that remaps any of these (e.g. formula -> something other than
    # EQUATION) silently corrupts every doc; pin the load-bearing keys.
    assert _LABEL_MAP["formula"] is BlockType.EQUATION
    assert _LABEL_MAP["section_header"] is BlockType.HEADING
    assert _LABEL_MAP["table"] is BlockType.TABLE
    assert _LABEL_MAP["picture"] is BlockType.FIGURE
    assert _LABEL_MAP["code"] is BlockType.CODE


def test_label_value_reads_enum_value():
    class _L:
        value = "formula"

    class _Item:
        label = _L()

    assert _label_value(_Item()) == "formula"


def test_quality_evidence_keeps_native_grades_and_labels_scores_uncalibrated():
    from docling.datamodel.document import ConfidenceReport

    evidence = _quality_evidence(ConfidenceReport(pages={
        1: {"parse_score": 0.9, "layout_score": 0.8, "ocr_score": 0.7},
        2: {"parse_score": 1.0, "layout_score": 0.9, "ocr_score": 0.8},
    }))

    assert evidence["grades"] == {
        "parse": "excellent",
        "layout": "good",
        "ocr": "fair",
    }
    assert evidence["raw_scores"] == {
        "parse": 0.95,
        "layout": 0.85,
        "ocr": 0.75,
    }
    assert evidence["pages_with_scores"] == {"parse": 2, "layout": 2, "ocr": 2}
    assert evidence["aggregation"] == {
        "parse": "mean_of_page_scores",
        "layout": "mean_of_page_scores",
        "ocr": "mean_of_page_scores",
    }
    assert evidence["calibrated"] is False
    assert "Table quality is omitted" in evidence["note"]


def test_quality_evidence_labels_document_level_scores():
    from docling.datamodel.document import ConfidenceReport

    evidence = _quality_evidence(ConfidenceReport(layout_score=0.91))

    assert evidence["aggregation"] == {"layout": "document_score"}
    assert evidence["pages_with_scores"] == {}


def test_cuda_formula_preflight_finds_missing_python_header(tmp_path, monkeypatch):
    class Cuda:
        @staticmethod
        def is_available():
            return True

    class Torch:
        cuda = Cuda()

    monkeypatch.setitem(sys.modules, "torch", Torch())
    monkeypatch.setattr(
        "pdf2md.engines.docling.sysconfig.get_paths",
        lambda: {"include": str(tmp_path)},
    )

    assert missing_cuda_python_headers("auto") == tmp_path / "Python.h"
    assert missing_cuda_python_headers("cpu") is None


def test_caption_bbox_resolves_and_passes_through():
    # captions are prov bboxes (BOTTOMLEFT), not flipped.
    class _Prov:
        def __init__(self, bbox):
            self.bbox = bbox

    class _Item:
        def __init__(self, prov):
            self.prov = prov

    class _Ref:
        def __init__(self, item):
            self._item = item

        def resolve(self, doc):
            return self._item

    class _Pic:
        captions = [_Ref(_Item([_Prov(_BBox(5, 80, 60, 70, "BOTTOMLEFT"))]))]

    bb = _caption_bbox(doc=None, pic=_Pic())
    assert (bb.x0, bb.y0, bb.x1, bb.y1) == (5, 80, 60, 70)


def _text_item(ref, text, bbox):
    box = SimpleNamespace(l=bbox[0], t=bbox[1], r=bbox[2], b=bbox[3])
    return SimpleNamespace(self_ref=ref, text=text, prov=[SimpleNamespace(page_no=1, bbox=box)])


def _fold(texts, in_body):
    """Run figure-text recovery over a page whose one figure spans 100..300 both ways."""
    items = [_text_item(f"#/texts/{i}", text, bbox) for i, (text, bbox) in enumerate(texts)]
    body = [items[i] for i in in_body]
    doc = SimpleNamespace(texts=items, iterate_items=lambda: [(item, 0) for item in body])
    figure = FigureRef(block_id="#/pictures/0", page=1, bbox=BBox(100, 300, 300, 100))
    blocks = [
        Block(id=item.self_ref, type=BlockType.PARAGRAPH, text=item.text, page=1,
              bbox=BBox(item.prov[0].bbox.l, item.prov[0].bbox.t,
                        item.prov[0].bbox.r, item.prov[0].bbox.b))
        for item in body
    ]
    kept = DoclingEngine._recover_figure_text(None, doc, [figure], blocks)
    return figure.labels.text if figure.labels else None, [b.text for b in kept]


def test_plot_text_left_in_the_body_goes_to_its_figure():
    labels, body = _fold(
        [("Energy (eV)", (150, 120, 220, 110)),  # attached to the picture, as Docling 2.108 did
         ("■", (200, 210, 200, 202)),            # left in the body by 2.159
         ("The gap closes.", (100, 90, 300, 80))],
        in_body=[1, 2],
    )
    assert labels == "Energy (eV)\n■"
    assert body == ["The gap closes."]


def test_a_sentence_inside_a_figure_box_stays_in_the_body():
    sentence = "A paragraph the layout model drew a figure box around by mistake"
    assert _fold([(sentence, (120, 250, 280, 240))], in_body=[0]) == (None, [sentence])


@pytest.mark.parametrize("device, dtype", [("cpu", "float32"), ("mps", "float32"), ("cuda", None)])
def test_formula_precision_follows_the_device_the_model_gets(monkeypatch, device, dtype):
    InputFormat = pytest.importorskip("docling.datamodel.base_models").InputFormat

    monkeypatch.setattr(docling_adapter, "resolved_device", lambda _: device)
    monkeypatch.setattr(docling_adapter, "missing_cuda_python_headers", lambda _: None)
    options = DoclingEngine(device="cpu")._converter.format_to_options[InputFormat.PDF]
    engine = options.pipeline_options.code_formula_options.engine_options
    assert getattr(engine, "torch_dtype", None) == dtype


def _converter_with(stage, calls):
    pipeline = SimpleNamespace(enrichment_pipe=[SimpleNamespace(), stage])
    return SimpleNamespace(
        initialize_pipeline=calls.append, initialized_pipelines={"pdf": pipeline}
    )


@pytest.mark.parametrize("wrapped", [True, False])
def test_formula_model_keeps_its_token_cache(wrapped):
    pytest.importorskip("docling.datamodel.base_models")
    model = SimpleNamespace(generation_config=SimpleNamespace(use_cache=False))
    engine = SimpleNamespace(vlm_model=model)
    stage = SimpleNamespace(engine=SimpleNamespace(actual_engine=engine) if wrapped else engine)
    calls = []
    docling_adapter._use_formula_cache(_converter_with(stage, calls))
    assert model.generation_config.use_cache is True
    assert [c.value for c in calls] == ["pdf"]


def test_a_formula_model_that_moved_is_reported(caplog):
    pytest.importorskip("docling.datamodel.base_models")
    docling_adapter._use_formula_cache(_converter_with(SimpleNamespace(engine=None), []))
    assert "equations may read slowly" in caplog.text


class _Ref:
    def __init__(self, item):
        self.item = item

    def resolve(self, doc):
        return self.item


def _doc_with_discarded_table():
    """What Docling 2.159 returns for a table past its decoder's limit: one cell, and the
    text under it item by item, which `iterate_items` also yields as body."""
    group = SimpleNamespace(self_ref="#/groups/0")
    inside = [
        _text_item("#/texts/1", "0.0188", (40, 690, 60, 680)),
        _text_item("#/texts/2", "0.0002", (10, 678, 30, 668)),
        _text_item("#/texts/3", "0.0001", (10, 689, 30, 679)),
        _text_item("#/texts/4", "0.0375", (40, 679, 60, 669)),
    ]
    prov = [SimpleNamespace(page_no=1, bbox=SimpleNamespace(l=5, t=700, r=70, b=660))]
    table = SimpleNamespace(
        self_ref="#/tables/0", label="table", prov=prov, text="",
        data=SimpleNamespace(table_cells=[SimpleNamespace(ref=_Ref(group))]),
    )
    after = _text_item("#/texts/5", "Body text.", (5, 600, 70, 590))

    def iterate_items(root=None):
        items = inside if root is group else [table, *inside, after]
        return [(item, 1) for item in items]

    return SimpleNamespace(tables=[table], iterate_items=iterate_items), table


def test_a_discarded_table_keeps_its_lines_once():
    doc, table = _doc_with_discarded_table()
    engine = DoclingEngine.__new__(DoclingEngine)
    raw = {}
    data = engine._table(doc, table, raw)
    assert (data.structure_lost, data.gfm, raw) == (True, "", {})
    assert data.preformatted == "0.0001  0.0188\n0.0002  0.0375"
    assert [b.id for b in engine._blocks(doc)] == ["#/tables/0", "#/texts/5"]


def test_a_discarded_table_is_an_image_with_its_text_and_a_high_finding(tmp_path):
    block = Block("#/tables/0", BlockType.TABLE, "", 1, BBox(5, 700, 70, 660))
    data = TableData("#/tables/0", 1, block.bbox, gfm="", preformatted="0.0001  0.0188",
                     structure_lost=True)
    enrich_tables([data], {}, SimpleNamespace(page_chars=lambda _: None, vocab=frozenset()))
    assert [f["kind"] for f in data.grid_audit["findings"]] == ["structure_lost"]
    _, authoritative = _table_crops([block], [data])
    assert authoritative == {"#/tables/0"}

    ctx = SimpleNamespace(tables={data.block_id: data}, figures={})
    block.extra["crop_path"] = "assets/t.png"
    text, status, flag = _render_block(block, ctx, [])
    assert "![table](assets/t.png)\n\n```\n0.0001  0.0188\n```" in text
    assert (status, flag.severity) == (CoverageStatus.CROPPED, "high")
    assert flag.reason == "table without rows or columns; read it from the image"

    del block.extra["crop_path"]
    text, status, flag = _render_block(block, ctx, [])
    assert text.endswith("```\n0.0001  0.0188\n```")
    assert (status, flag.severity) == (CoverageStatus.FLAGGED, "high")
