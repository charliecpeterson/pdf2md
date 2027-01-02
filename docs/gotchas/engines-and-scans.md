# Gotchas: Engines & Scans

Which parser reads what, and the one page shape that inverts every check.


- **A scan carrying someone else's OCR is detected and treated as a scan.** This is the one
  condition under which the whole verification layer inverts: the text layer exists, so
  nothing routes the page down the scanned path, and every glyph check then verifies the
  engine against the same wrong characters and reports agreement. `GlyphIndex.scanned_overlay`
  identifies it from two properties, both structural — one image covering most of the page,
  and the text over it drawn in render mode 3 (invisible), which is what an OCR overlay must
  use and what page text never does. Geometry alone is not enough: a full-page figure plate
  carries labels inside its own bounds and is indistinguishable by position. Measured across
  44 documents and 828 pages, the pair flags 30/30 pages of a 1972 scan and nothing else.
  `page_chars` then reports those pages as having no layer, so the existing scanned-page
  machinery takes over.
- **MinerU reads a scan's tables better, and the claim now has ten documents behind it.**
  It was one: a 1972 compilation where MinerU recovered 99% of the printed grid against
  Docling's 21%. Converting ten scanned documents (251 pages) both ways on one machine at
  one revision -- engine the only variable -- MinerU finds **217 tables against 138**,
  carries a structural finding on **51% of them against 92%**, recovers **12% more clean
  value tokens at a lower malformed rate** (5.3% against 7.7%), and runs in **19 minutes
  against 31**. It never found fewer tables on any document. The per-kind split says where
  the difference lives: `merged_cells` 91 -> 2, `shifted_values` 64 -> 12,
  `header_absorbed_data` 7 -> 0, `row_count` level (105 -> 98). **`decimal_separator_lost`
  reads 6 -> 12 and that comparison is invalid**: the check needs a column of mostly-decimal
  values to judge at all, and Docling's grids offer one in 13 of 138 tables against MinerU's
  155 of 217 (on the 1972 compilation, 3 of 82 against 143 of 144). Per table the check can
  actually judge it is 46% against 8% -- MinerU is six times better on the axis the raw
  counts called worse. Docling's zero there is a grid too collapsed to have a decimal column,
  not a grid without lost decimals. Counting findings across two engines only compares
  populations the checks could reach equally.
  `table_verification_coverage` stays 0/N for
  both, because on a scan the crop is authoritative and every cell is a candidate -- the
  structural findings are the discriminator, not the coverage row. **Read MinerU's table
  artifacts as `mineru_<page>_table_<n>.json`**, not `tables_*.json`: globbing the Docling
  shape made every MinerU finding vanish and the engine read as flawless.
- **Detecting the overlay fixes the posture, not the transcription.** The kept text is still
  whoever digitised the paper, and on an old scan that is the worst reading available.
  Measured over all 99 pages of a 1972 data table, scored against the printed row grid the
  two engines between them establish (97 values, no labels needed — every atom's table uses
  the same grid): Docling on the embedded layer recovers 21% of each page's grid with 22.9%
  of value tokens malformed, and MinerU 99% with 0.6%, on 145 tables against 82. The audit
  built here agrees independently: 1 of MinerU's 145 tables carries a structural finding
  against 79 of Docling's 82. `--force-ocr` sits between them (8% on a three-page sample).
  The pipeline warns and names `--engine mineru` when it detects the case.
- **`--ocr-page-vlm` transcribes whole scanned pages (page-level replacement).** `_vlm_ocr_pages`
  renders each scanned page, sends it to the vision model, and collapses that page's prose blocks
  into one transcription block (`text_source="vlm-page"`); figures still crop. It runs before
  `build_structure` (which consumes the block list). When it's on, `_get_engine` skips Docling's
  slow `force_full_page_ocr` even under `--force-ocr` — the VLM re-transcribes, so that OCR would
  just be discarded. A failed transcription emits a visible page marker and retains the page image.
- **MinerU runs outside the project environment.** Select it with `--engine mineru` and point
  `--mineru-executable` at that environment's CLI. The adapter consumes native middle JSON,
  then pdf2md renders source crops and applies the normal coverage and chart-safety gates.
  Do not combine MinerU with `--ocr-page-vlm`: page replacement would discard its element structure.
- **A page's visible box does not always start at (0, 0), and engines report
  coordinates relative to it.** pdfium is absolute user space -- charboxes,
  `set_cropbox`, page-object bounds -- so on a page with a non-zero MediaBox or
  CropBox corner every glyph check reads ink that far from the text it is
  scoring. Measured: an ACS paper with origin (9, 9) scored mean word recall
  0.53 and an Elsevier one with CropBox (20, 62) scored 0.21; shifting by
  exactly the origin put both above 0.94. Three of 17 documents were affected,
  and they were the three worst-scoring in the corpus. `engines/base.py`'s
  `normalize_page_origin` canonicalizes on user space at the seam (so
  `Block.bbox`, `TableData.bbox`, `FigureRef.bbox`/`caption_bbox` and
  `RawCell.bbox` are all absolute from there on), and `render.py` subtracts the
  origin again when mapping into the rendered raster, which covers the visible
  box. A (0, 0)-origin document is untouched by both.
- **The accounting invariant covers detected blocks, so a page lost whole escapes it.**
  Docling carries on past a page a model failed on and returns `partial_success`, which the
  adapter did not read. A GPU out of memory cost a 545-page book all but one block, and the
  bundle said "complete", no action required. `lost_pages.py` now compares pages with
  blocks against pages with content, for every engine, and a parse that lost pages to an
  error is never reused or resumed. Count `source_regions`, not `block.page`: a paragraph
  continued overleaf is one block filed under its first page, and by `page` alone the last
  lines of a chapter read as lost in two of the three textbooks tried. Counted that way, no
  page with content came back empty across 68 sound conversions (4,016 pages).
- Docling block/prov bboxes are bottom-left origin (`y0 > y1`); `render.py` flips Y.
  Don't re-flip elsewhere. **Exception: table-cell bboxes are TOPLEFT** — the docling
  adapter (`_cell_bbox`) flips them to bottom-left so enrich's glyph lookups (script
  overlay, font-decode refill) land on the right region.
- Docling formulas are `TextItem`s with label `formula` (self_ref `#/texts/N`),
  not a separate collection. The adapter maps label → `BlockType.EQUATION`.
- Book splitting selectively expands Part-like bookmark containers into chapter files,
  restores out-of-order destinations to source-page order, and can use two or more
  numbered chapter headings when a Part has no chapter bookmarks. PDFs without that
  evidence remain split at their top-level bookmarks. Inline sub/superscripts are
  recovered from glyph geometry (`scripts.py`, default on); a residual ceiling remains
  where the engine renders an exponent unlike the raw glyphs.
