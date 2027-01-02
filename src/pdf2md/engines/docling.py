"""Docling adapter: translate a DoclingDocument into pdf2md's schema.

The only module that imports docling, and pure translation — no pdfium, no
verification. Blocks come out in Docling's reading order; tables and figures are
matched back to their blocks by `self_ref`; text is normalized (Greek-letter glyph
names, orphan combining marks). The ligature/script/equation verification — which
needs glyph geometry — runs afterwards in `enrich`, off the engine, so any engine
inherits it. Tables ship their structured cells (`RawTable`) for `enrich` to rebuild.
"""

from __future__ import annotations

import math
import sysconfig
from contextlib import contextmanager
from functools import cache
from importlib.metadata import version
from pathlib import Path
from statistics import fmean

from pdf2md.engines.base import EngineResult
from pdf2md.engines.docling_probe import crashing_page
from pdf2md.logging import get_logger
from pdf2md.normalize import normalize_text
from pdf2md.schema import (
    BBox,
    Block,
    BlockType,
    FigureLabels,
    FigureRef,
    RawCell,
    RawTable,
    SourceSpan,
    TableData,
)
from pdf2md.tables import compact_gfm

log = get_logger("engines.docling")

# Docling DocItemLabel value -> our BlockType.
_LABEL_MAP = {
    "title": BlockType.HEADING,
    "section_header": BlockType.HEADING,
    "text": BlockType.PARAGRAPH,
    "paragraph": BlockType.PARAGRAPH,
    "list_item": BlockType.LIST,
    "table": BlockType.TABLE,
    "picture": BlockType.FIGURE,
    "formula": BlockType.EQUATION,
    "code": BlockType.CODE,
    "caption": BlockType.CAPTION,
    "footnote": BlockType.FOOTNOTE,
    "page_header": BlockType.PAGE_HEADER,
    "page_footer": BlockType.PAGE_FOOTER,
}

def _label_value(item) -> str:
    label = getattr(item, "label", None)
    return getattr(label, "value", str(label))


def _prov(item) -> tuple[int | None, BBox | None]:
    prov = getattr(item, "prov", None)
    if not prov:
        return None, None
    p = prov[0]
    b = p.bbox
    return p.page_no, BBox(x0=b.l, y0=b.t, x1=b.r, y1=b.b)


def _source_spans(item) -> list[SourceSpan]:
    return [SourceSpan(p.page_no, BBox(p.bbox.l, p.bbox.t, p.bbox.r, p.bbox.b))
            for p in getattr(item, "prov", None) or []]


def _discarded_cell_text(doc, table) -> list:
    """The text items of a table Docling found no rows in, or nothing for any other table.

    Its table model stops after 1,024 cells. Up to 2.108 the grid cut off there was
    returned as if whole (a printed 1,150 values came back as 918, 276 of the cells
    holding several). 2.159 discards it and hangs the text under one cell, where it is
    both the table and, item by item, part of the body."""
    data = getattr(table, "data", None)
    cells = getattr(data, "table_cells", None) or []
    ref = getattr(cells[0], "ref", None) if len(cells) == 1 else None
    if ref is None:
        return []
    return [item for item, _ in doc.iterate_items(root=ref.resolve(doc))
            if (getattr(item, "text", None) or "").strip()]


def _printed_lines(items: list) -> str:
    """Text items set out as the lines they were printed on, left to right."""
    lines: list[list[tuple[BBox, str]]] = []
    placed = [(_prov(item)[1], normalize_text(item.text).strip()) for item in items]
    for bbox, text in sorted((p for p in placed if p[0]), key=lambda p: -(p[0].y0 + p[0].y1)):
        if lines:
            last = lines[-1][0][0]
            middle = (bbox.y0 + bbox.y1) / 2
            if min(last.y0, last.y1) <= middle <= max(last.y0, last.y1):
                lines[-1].append((bbox, text))
                continue
        lines.append([(bbox, text)])
    printed = ["  ".join(t for _, t in sorted(line, key=lambda p: p[0].x0)) for line in lines]
    return "\n".join(printed + [text for bbox, text in placed if bbox is None])


def _list_text(item, text: str, marker: str) -> str:
    """Retain explicit item identity in the text every downstream consumer reads."""
    if not text.strip() or not any(char.isalnum() for char in marker):
        return text
    text = text.strip()
    labelled = f"{marker} {text}"
    already_present = text == marker or (
        text.startswith(marker) and text[len(marker):len(marker) + 1].isspace())
    # Some backends retain the marker in text. Conversely, an item numbered 1
    # can genuinely start with "1 sample": orig distinguishes that repetition.
    original = " ".join((getattr(item, "orig", None) or "").split())
    if already_present and original != " ".join(labelled.split()):
        return text
    return labelled


# Text Docling extracted from inside a figure and attached to the Picture (see
# `_recover_figure_text`): the caption, axis titles, and tick labels. Exact characters when
# the figure is born-digital (PDF text layer), an OCR read when it's a scan — the adapter
# can't cleanly tell which, so the note says "read", not "OCR'd", and confidence stays
# modest since the grouping/ordering into labels is heuristic and the crop stays source.
_FIGURE_TEXT_CONFIDENCE = 0.5
_FIGURE_TEXT_NOTE = (
    "text the engine read inside the figure (caption, axis titles, tick labels) — "
    "verify against the image; the crop is authoritative"
)
# Longest body paragraph inside a figure's box that is still plot text. Over 29 papers
# all 30 blocks this short were ticks, legends and markers; the other three were two
# author lists and a caption.
_PLOT_TEXT_WORDS = 6
# Enough of an engine error to say what happened; a CUDA one runs to a paragraph.
_ERROR_CHARS = 90


def _quality_evidence(
    report, bitmap_crash_page: int | None = None, errors=()
) -> dict[str, object]:
    """Retain Docling's document grades without treating its scores as probabilities."""
    grades: dict[str, str] = {}
    scores: dict[str, float] = {}
    page_counts: dict[str, int] = {}
    aggregation: dict[str, str] = {}
    for name in ("parse", "layout", "ocr"):
        score = float(getattr(report, f"{name}_score"))
        if not math.isfinite(score):
            page_scores = [
                float(getattr(page, f"{name}_score"))
                for page in report.pages.values()
                if math.isfinite(float(getattr(page, f"{name}_score")))
            ]
            if not page_scores:
                continue
            score = fmean(page_scores)
            page_counts[name] = len(page_scores)
            aggregation[name] = "mean_of_page_scores"
        else:
            aggregation[name] = "document_score"
        single_score = type(report)(**{f"{name}_score": score})
        grades[name] = single_score.mean_grade.value
        scores[name] = round(score, 6)
    evidence = {
        "source": "Docling ConversionResult.confidence",
        "calibrated": False,
        "grades": grades,
        "raw_scores": scores,
        "pages_with_scores": page_counts,
        "aggregation": aggregation,
        "note": (
            "Grades use Docling's document score when available, otherwise the mean "
            "retained per-page score. Raw engine scores are not stable probabilities. "
            "Table quality is omitted because its score is not implemented."
        ),
    }
    if bitmap_crash_page is not None:
        evidence["bitmap_content_skipped"] = (
            f"docling-parse crashes decoding page {bitmap_crash_page}, so bitmap content "
            "was skipped for the whole document and embedded raster images were not OCR'd"
        )
    # Docling carries on past a page a model failed on and returns the rest.
    page_errors: dict[str, str] = {}
    for error in errors:
        page = getattr(error, "page_no", None)
        if page is not None:
            message = " ".join(str(error.error_message).split())
            page_errors.setdefault(str(page), message[:_ERROR_CHARS])
    if page_errors:
        evidence["page_errors"] = page_errors
    return evidence


@cache
def resolved_device(device: str) -> str:
    """The device Docling will actually run models on, which the configured one does
    not say: `auto` resolves against what torch can see and quietly lands on CPU when
    it sees nothing. The layout detector makes marginally different calls per device,
    so this is part of what produced a bundle and belongs in provenance, not only in
    diagnostics. A device that cannot be used returns a string starting `unavailable:`
    rather than raising -- the same configuration raises later, from the engine, where
    a failed conversion is the honest report.
    """
    try:
        from docling.utils.accelerator_utils import decide_device

        return decide_device(device)
    except Exception as exc:  # noqa: BLE001 - a device probe must not fail a run
        return f"unavailable: {exc}"


def missing_cuda_python_headers(device: str) -> Path | None:
    """Return the missing header path when Docling formula CUDA would fail to compile."""
    if device not in {"auto", "cuda"}:
        return None
    try:
        import torch
    except ImportError:
        return None
    if not torch.cuda.is_available():
        return None
    header = Path(sysconfig.get_paths()["include"]) / "Python.h"
    return header if not header.is_file() else None


def _bbox_center_inside(outer: BBox, inner: BBox) -> bool:
    """True if inner's center point lies within outer. Both are BOTTOMLEFT prov bboxes
    (y0 >= y1), so bound each axis by min/max rather than assuming which corner is which."""
    cx, cy = (inner.x0 + inner.x1) / 2, (inner.y0 + inner.y1) / 2
    return (
        min(outer.x0, outer.x1) <= cx <= max(outer.x0, outer.x1)
        and min(outer.y0, outer.y1) <= cy <= max(outer.y0, outer.y1)
    )


def _caption_bbox(doc, pic) -> BBox | None:
    """Bbox of a picture's first caption item (BOTTOMLEFT prov, like blocks) so
    `enrich` can font-decode-refill a garbled caption from the glyph layer."""
    caps = getattr(pic, "captions", None) or []
    for ref in caps:
        item = ref.resolve(doc)
        prov = getattr(item, "prov", None)
        if prov:
            b = prov[0].bbox
            return BBox(x0=b.l, y0=b.t, x1=b.r, y1=b.b)
    return None


def _cell_bbox(cell, page_height: float | None) -> BBox | None:
    b = getattr(cell, "bbox", None)
    if b is None:
        return None
    # Table-cell bboxes come in TOPLEFT origin, unlike block prov bboxes (BOTTOMLEFT,
    # y0>y1). Flip Y so a cell bbox matches pdfium's coordinate space — otherwise
    # enrich's glyph lookups (script overlay, font-decode refill) land on the wrong
    # part of the page.
    if page_height is not None and getattr(getattr(b, "coord_origin", None), "name", "") == "TOPLEFT":
        return BBox(x0=b.l, y0=page_height - b.t, x1=b.r, y1=page_height - b.b)
    return BBox(x0=b.l, y0=b.t, x1=b.r, y1=b.b)


def _raw_cell(c, page_height: float | None) -> RawCell:
    return RawCell(
        text=normalize_text(getattr(c, "text", "") or ""),
        bbox=_cell_bbox(c, page_height),
        row=c.start_row_offset_idx,
        col=c.start_col_offset_idx,
        row_span=c.end_row_offset_idx - c.start_row_offset_idx,
        col_span=c.end_col_offset_idx - c.start_col_offset_idx,
        header=getattr(c, "column_header", False) or getattr(c, "row_header", False),
        column_header=bool(getattr(c, "column_header", False)),
    )

@contextmanager
def _bitmap_content_skipped():
    """Make Docling's parser backend skip bitmap content for the conversions inside.

    docling-parse can trap while decoding some embedded images (see
    `docling_probe`). Docling builds its content settings in one module-level
    function, called whenever a page is parsed, so wrapping that function is
    enough and nothing else in Docling is touched. What is lost is Docling's
    knowledge of where raster images sit: it OCRs an embedded image only when
    it knows about it. Born-digital text is unaffected."""
    from docling.backend import docling_parse_backend as backend
    from docling_parse.pdf_parser import ContentLevel

    original = backend._make_docling_parse_page_content_config

    def without_bitmaps(**kwargs):
        config = original(**kwargs)
        config.bitmaps_content_level = ContentLevel.SKIP
        return config

    backend._make_docling_parse_page_content_config = without_bitmaps
    try:
        yield
    finally:
        backend._make_docling_parse_page_content_config = original


def _use_formula_cache(converter) -> None:
    """Let the formula model keep what it computed for the tokens it already wrote.

    Docling 2.159 asks for that in a generation config, where transformers 4 takes the
    value for an unset default and uses the model's own, which is off. Each token then
    recomputes the whole sequence: 33 equations took 150 s instead of 23 on an RTX 4090."""
    from docling.datamodel.base_models import InputFormat

    converter.initialize_pipeline(InputFormat.PDF)
    found = False
    for pipeline in converter.initialized_pipelines.values():
        for stage in pipeline.enrichment_pipe:
            engine = getattr(stage, "engine", None)
            model = getattr(getattr(engine, "actual_engine", engine), "vlm_model", None)
            if model is not None:
                model.generation_config.use_cache = True
                found = True
    if not found:
        log.warning("Docling's formula model is not where it was; equations may read slowly")


def _formula_options_for_cpu():
    """Docling's formula model at float32.

    Docling runs it on the CPU on every machine without CUDA, Apple's included, and asks
    for bfloat16, which most CPUs have no fast multiply for. One equation took 7 s at
    float32 and 36 s at bfloat16 on a busy M2 Ultra. Over 131 equations of six papers the
    text layer left 56 needing their image at float32 and 58 at bfloat16."""
    from docling.datamodel.pipeline_options import CodeFormulaVlmOptions
    from docling.datamodel.vlm_engine_options import TransformersVlmEngineOptions

    return CodeFormulaVlmOptions.from_preset(
        "codeformulav2", engine_options=TransformersVlmEngineOptions(torch_dtype="float32")
    )


class DoclingEngine:
    name = "docling"

    def __init__(
        self,
        *,
        formula_enrichment: bool = True,
        force_ocr: bool = False,
        skip_ocr: bool = False,
        artifacts_path: str | None = None,
        device: str = "auto",
    ) -> None:
        from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption

        missing_header = missing_cuda_python_headers(device) if formula_enrichment else None
        if missing_header is not None:
            raise RuntimeError(
                f"CUDA formula enrichment needs Python development headers ({missing_header}); "
                "install the matching python-devel package or use --no-formula"
            )

        opts = PdfPipelineOptions()
        opts.do_formula_enrichment = formula_enrichment
        if formula_enrichment and resolved_device(device).split(":")[0] in {"cpu", "mps"}:
            opts.code_formula_options = _formula_options_for_cpu()
        # RapidOCR installs its own INFO handler and otherwise prints three model-path
        # messages per converter initialization. Warnings still surface; routine model
        # selection belongs behind pdf2md's concise progress output.
        opts.ocr_options = RapidOcrOptions(
            rapidocr_params={"Global.log_level": "WARNING"}
        )
        # Skip OCR entirely (layout + figure detection still run) when --ocr-page-vlm will
        # transcribe every page itself — Docling's OCR would just be re-done and discarded.
        opts.do_ocr = not skip_ocr
        # Re-OCR the page images instead of trusting the embedded text layer — for a PDF
        # whose "text" is itself degraded OCR ("?3astman" for "Eastman"), which we can't
        # tell from good born-digital text. Downstream treats it as a scan (see GlyphIndex).
        if force_ocr and not skip_ocr:
            opts.ocr_options.force_full_page_ocr = True
        if artifacts_path:
            opts.artifacts_path = artifacts_path
        opts.accelerator_options = AcceleratorOptions(device=AcceleratorDevice(device))
        self._converter = DocumentConverter(
            format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)}
        )
        self._formula_enrichment = formula_enrichment

    def pages_seen(self) -> int | None:
        """Pages docling has read off the PDF and fed into its pipeline, or None.

        Read from the pipeline's own page-size map, which its producer thread fills
        one page at a time as it hands them to the first stage. It is a measure of
        work *accepted*, not work done, and the difference is the queue between
        them: `queue_max_size` defaults to 100, so a document of fewer pages than
        that is fed in within seconds and this returns its page count for the rest
        of the parse. Only past the queue's depth does the producer block and the
        number start tracking the work. `_read_heartbeat` says so rather than
        implying a document is nearly finished. Best effort by construction: if
        docling's internals move, the heartbeat loses its count and nothing else.
        """
        try:
            for pipeline in self._converter.initialized_pipelines.values():
                seen = getattr(pipeline, "_page_sizes_by_no", None)
                if seen:
                    return len(seen)
        except Exception:  # noqa: BLE001 - introspection is never load-bearing
            return None
        return None

    def convert(self, pdf_path: Path) -> EngineResult:
        log.info("docling converting %s", pdf_path)
        if self._formula_enrichment:
            _use_formula_cache(self._converter)
        bad_page = crashing_page(pdf_path)
        if bad_page is None:
            conversion = self._converter.convert(str(pdf_path))
        else:
            from pdf2md.engines.select import _SCAN_SHARE, scanned_share

            if scanned_share(pdf_path) >= _SCAN_SHARE:
                raise RuntimeError(
                    f"docling-parse crashes on page {bad_page} and this document is a scan, "
                    "where Docling needs the bitmap content it would have to skip to find "
                    "text to OCR; use --engine marker"
                )
            log.warning(
                "docling-parse crashes decoding page %d; converting with bitmap content "
                "skipped, so embedded raster images are not OCR'd",
                bad_page,
            )
            with _bitmap_content_skipped():
                conversion = self._converter.convert(str(pdf_path))
        doc = conversion.document

        blocks = self._blocks(doc)
        raw_tables: dict[str, RawTable] = {}
        tables = [self._table(doc, t, raw_tables) for t in doc.tables]
        figures = [self._figure(doc, p) for p in doc.pictures]
        blocks = self._recover_figure_text(doc, figures, blocks)
        page_sizes = {no: (pg.size.width, pg.size.height) for no, pg in doc.pages.items()}

        return EngineResult(
            blocks=blocks,
            tables=tables,
            figures=figures,
            page_sizes=page_sizes,
            engine_versions={"docling": version("docling"), "pdf2md": version("pdf2md")},
            quality_evidence=_quality_evidence(conversion.confidence, bad_page, conversion.errors),
            raw_tables=raw_tables,
        )

    def _blocks(self, doc) -> list[Block]:
        """Pure Docling -> schema translation. The verification layer (scripts,
        ligatures, equation cross-check, OCR detection) runs afterwards in
        `enrich.enrich_blocks`, off the engine, so any engine inherits it."""
        blocks: list[Block] = []
        in_tables = {t.self_ref for table in doc.tables for t in _discarded_cell_text(doc, table)}
        for item, _level in doc.iterate_items():
            if item.self_ref in in_tables:
                continue
            btype = _LABEL_MAP.get(_label_value(item), BlockType.OTHER)
            page, bbox = _prov(item)
            if page is None:
                continue
            raw = getattr(item, "text", "") or ""
            text = normalize_text(raw)
            # A block whose only content was extraction noise (an orphaned
            # combining mark) is now empty; skip it rather than emit a stray
            # glyph. Genuinely empty blocks (raw already blank) still flow
            # through to the emitter's empty-block marker.
            if raw.strip() and not text.strip():
                continue
            extra: dict = {}
            if btype is BlockType.LIST:
                marker = normalize_text(getattr(item, "marker", None) or "").strip()
                if marker:
                    extra["list_marker"] = marker
                    text = _list_text(item, text, marker)
            level = getattr(item, "level", None)
            if level is not None:
                extra["level"] = level
            blocks.append(
                Block(id=item.self_ref, type=btype, text=text, page=page, bbox=bbox,
                      engine=self.name, extra=extra, source_spans=_source_spans(item))
            )
        return blocks

    def _table(self, doc, t, raw_tables: dict[str, RawTable]) -> TableData:
        """Translate a table: Docling's own rendering as the fallback markup, plus
        the structured cells for `enrich` to rebuild with recovered scripts."""
        page, bbox = _prov(t)
        if printed := _discarded_cell_text(doc, t):
            return TableData(
                block_id=t.self_ref, page=page or 0, bbox=bbox, gfm="",
                preformatted=_printed_lines(printed), structure_lost=True,
            )
        ph = doc.pages[page].size.height if page is not None and page in doc.pages else None
        data = getattr(t, "data", None)
        cells = getattr(data, "table_cells", None) if data else None
        spanning = any(c.row_span > 1 or c.col_span > 1 for c in cells) if cells else False
        if cells:
            raw_tables[t.self_ref] = RawTable(
                cells=[_raw_cell(c, ph) for c in cells],
                num_rows=data.num_rows, num_cols=data.num_cols,
            )
        return TableData(
            block_id=t.self_ref, page=page or 0, bbox=bbox,
            gfm=compact_gfm(normalize_text(t.export_to_markdown(doc))),
            html=normalize_text(t.export_to_html(doc)) if spanning else None,
            has_spanning_cells=spanning,
        )

    def _figure(self, doc, p) -> FigureRef:
        page, bbox = _prov(p)
        caption = p.caption_text(doc) if hasattr(p, "caption_text") else None
        return FigureRef(
            block_id=p.self_ref, page=page or 0, bbox=bbox,
            caption=normalize_text(caption) if caption else None,
            caption_bbox=_caption_bbox(doc, p),
        )

    def _recover_figure_text(
        self, doc, figures: list[FigureRef], blocks: list[Block]
    ) -> list[Block]:
        """Recover a figure's own printed text (caption, axis titles, tick labels) that Docling
        attaches to the Picture instead of the body reading order, so `iterate_items` never
        yields it and it would be silently dropped — the caption included. Collect those text
        items into the figure whose bbox they sit inside, as labels. Runs for every figure:
        born-digital gives exact text-layer characters, a scan gives Docling's OCR; either way
        model-free and the crop stays authoritative. `--figure-labels` supersedes this with a
        dedicated text-layer or vision read when the user asks for it.

        Docling 2.159 leaves some of that text in the body instead: a tick, a legend entry, a
        data marker drawn from a symbol font. Returns the blocks without those."""
        stray = {
            b.id for b in blocks
            if b.type is BlockType.PARAGRAPH and b.bbox is not None
            and len(b.text.split()) <= _PLOT_TEXT_WORDS
            and any(f.bbox is not None and f.page == b.page and _bbox_center_inside(f.bbox, b.bbox)
                    for f in figures)
        }
        body = {item.self_ref for item, _ in doc.iterate_items()} - stray
        orphans: list[tuple[int, BBox, str]] = []
        for t in doc.texts:  # doc order puts the caption first
            if t.self_ref in body:
                continue
            page, bbox = _prov(t)
            text = normalize_text(getattr(t, "text", "") or "")
            if page is not None and bbox is not None and text:
                orphans.append((page, bbox, text))
        for fig in figures:
            if fig.bbox is None:
                continue
            inside = [txt for pg, b, txt in orphans
                      if pg == fig.page and _bbox_center_inside(fig.bbox, b)]
            if inside:
                fig.labels = FigureLabels(
                    text="\n".join(inside),
                    confidence=_FIGURE_TEXT_CONFIDENCE,
                    note=_FIGURE_TEXT_NOTE,
                )
        return [b for b in blocks if b.id not in stray]
