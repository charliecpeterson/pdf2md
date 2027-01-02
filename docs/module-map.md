# Module map

What each module owns and why the boundary is where it is. `AGENTS.md` has the
short version.

```
src/pdf2md/
  pipeline.py   convert_file / convert_dir: the stage list, and per-document failure
                isolation for a batch. 121 lines; the work is in the three below.
  stages.py     the stages themselves, and the `_Run` state they hand along. Each takes
                that one object and mutates it, because extracted plainly they take
                fifteen arguments and read worse than the inline code. Three orderings
                are load-bearing and marked where they matter.
  finalize.py   the last stage: audit the emitted bundle, write the derived files, seal
                the version. provenance.json is written last and atomically, because its
                presence is what marks a version complete.
  run_identity.py what makes this run this run — the inputs `cache.run_fingerprint`
                hashes. Above cache.py because naming the engine means importing engines.
                Also `parse_fingerprint`: the same inputs with the implementation hash
                narrowed to the adapters and the state serializer, which is what a saved
                engine state has to match to be resumed from.
  scan_ocr.py   whole-page VLM transcription for scanned pages, including cache reuse and
                visible failure markers.
  visual.py     what *is* a figure: panel merging, journal-furniture removal, continued-
                fragment joining, caption association.
  figure_passes.py getting content out of one: chart data, printed labels, description.
                Four passes in descending order of trust — vector paths (near-lossless,
                default on), OCR-read axes, then a VLM estimate that only clears the floor
                when a model-free pre-scan calibrated the axes. The crop stays authoritative
                at every tier, which is why a withheld candidate is written, not dropped.
  vision_cache.py document-level inference-cache persistence, integrity checks, and
                  exact lookup/hit/write accounting.
  schema.py     all dataclasses + enums (Document, Section, Block, BBox, TableData, RawTable/RawCell, FigureRef, Provenance, CoverageReport, ConvertResult). FORMAT_VERSION lives here.
  cache.py      source SHA-256, readable document directories, run fingerprints,
                completed-version lookup, and version allocation. `claim_version` allocates
                by *creating* the directory, so the number is exclusive; the `claim.json` it
                leaves is what tells a crashed run apart from one happening right now.
                `crashed_versions` lists the ones a dead process on this host left, which
                is where a resume looks.
  archive.py    `pack` and `unpack`: one verified zip per document directory. A packed
                document is storage only; readers work on the directory.
  config.py     frozen Config dataclass loaded from TOML (no Pydantic).
  logging.py    NullHandler in the library; CLI installs the only handler.
                `Progress.heartbeat` takes a callable, so a long blocking stage that can
                count its own progress reports the count instead of only that it is alive.
                Where the count saturates, `stages._cpu_seconds` is what still moves.
  run_metrics.py sequential stage timings and work counts stored with provenance.
  cli.py        the two commands that write: convert and enrich, plus the Typer app.
  cli_inspect.py the ones that read: coverage / compare-runs / list / find / review-tables /
                prune / pack / unpack / version / doctor / models / line-reader. Registered by import —
                `cli` imports it after building `app`, so the decorators attach to the same
                instance.
  cli_report.py the last line of a run — accounting first, then the worst outstanding item,
                then where to look. That order is the point: it is the only part of the
                audit most people read.
  models.py     model warm-up and offline/reproducible local snapshots. Imports Docling's
                model downloader, the one Docling import outside `engines/`.

  engines/
    base.py     Engine Protocol + EngineResult (the swap seam; carries raw_tables for enrich).
    select.py   select_engine: the seam's front door. `--engine auto` picks MinerU for a scan
                and Docling otherwise, asking `GlyphIndex` rather than pdfium's text presence
                — an OCR-overlay scan has invisible text on every page and reads as 0%
                scanned otherwise. The batch path cannot share one engine under `auto`.
    docling.py  the only module that runs Docling. PURE translation → schema (no
                pdfium, no verification); tables ship RawTable cells for enrich to rebuild.
                Also `resolved_device`, the only place that can answer what `auto` meant.
    docling_probe.py parses the PDF one page at a time in a throwaway process, because
                docling-parse traps (SIGTRAP) on some pages instead of raising and takes
                the interpreter with it. Turns a dead process into a page number.
    mineru.py   external-CLI adapter for scans and difficult tables/equations. Reads native
                middle JSON only; pdf2md re-renders crops and ignores MinerU chart tables.
    marker.py   external-CLI adapter for Marker. Tables arrive as HTML, not positioned
                cells, so it supplies no `raw_tables`; the only engine here that emits
                inline mathematics as LaTeX.
    streaming.py reads an engine subprocess's output as it comes, so a long MinerU or
                Marker run reports progress and a silent stage still beats.

  enrich.py     engine-agnostic verification (GlyphIndex + enrich_blocks/tables/figures):
                ligature/diacritic repair, inline scripts, equation text-layer cross-check, OCR
                detection, font-decode refill (garbage prose refilled from the pdfium glyph
                layer). Reads pypdfium2 glyph geometry; any engine inherits it. resegment_ocr_prose
                re-splits RapidOCR's run-together words in scanned prose (wordninja; OCR blocks only).
                Repairs only; the read-only measuring moved to recall.py.
  lost_pages.py pages with content that came back without a single block: a marker and a
                high-severity review item each, or a failed run when half are gone. Any engine.
  recall.py     token-level signals, run after every repair so they measure the finished text.
                Per-block word recall vs the glyph layer (record_recall, a pass after
                enrich_tables so a block that renders from cells is measured against its markup
                rather than its empty text; both sides get the f-ligature expansion, else the
                layer's `con`+`guration` reads as loss), and record_symbol_loss, which recall
                structurally cannot be — one `χ` in 200 words scores 0.995 and passes.
  normalize.py  text cleanup (Greek glyph names, orphan combining marks, clean_reading) + vocab-
                validated ligature/diacritic word repair (religature, rejoin_split_word, vocabulary)
                + TeX f-ligature glyph expansion (expand_ligature_glyphs: pdfium's C0 control
                bytes \x1b-\x1f -> ff/fi/fl/ffi/ffl, \x02 soft hyphen -> join)
                + resegment_words (wordninja re-split of run-together OCR words, English-only).
  scripts.py    inline sub/superscript detector from glyph geometry (PageChars, apply_scripts).
                Also text_scriptsplit: whole-page reading with spaces at script-group boundaries,
                the numeric-conservation source side so glued layer exponents (`1019`) tokenize
                like typeset output (`10`, `19`).
  legibility.py symbol-font garbage detector (score_legibility/is_garbage): dingbat/PUA/glyph-name
                density. Gates the enrich refill and the emit `illegible` flag.
  preformat.py  console/ASCII-table detector (is_preformatted): banner/rule lines (+ pipe columns
                for tables). Routes code blocks, mislabelled console prose, and ASCII tables to
                fenced code-block emission with line structure preserved.
  confidence.py equation LaTeX vs text-layer cross-check scoring (assess_equation; RECOVER_BELOW, SCRAMBLED_ABOVE, HINT_MIN_CONF). Also render-back
                verification (--render-check, eqrender extra): draw an image-backed equation's LaTeX with mathtext and soft-IoU its stretched ink mask
                against the source crop — only where the text layer couldn't judge (scans/unjudged); evidence tiers on Block.extra.render_check.
  transcribe.py opt-in multi-pass: re-transcribe image-backed equation crops with local math-OCR (Surya). Transcriber seam + SuryaTranscriber + transcribe_equations.
  describe.py   opt-in (--describe): describe figure/table/equation crops with a vision model over an
                OpenAI-compatible API (ollama/vLLM/remote). Describer seam + OpenAIVisionDescriber.
  figure_geometry.py shapes read off a PDF page — drawn paths, the frames around them, and
                stamped marker forms. No notion of what a coordinate means; digitize.py maps
                them to data and judges the mapping. Split out so that dependency runs one way,
                because every figure defect found so far has lived on that boundary.
  digitize_vlm.py tier 2: estimate a raster plot's data with a vision model (vlm_digitize,
                vlm_digitize_consensus, pixel_fit). Shares nothing with the vector tier but the
                Digitization it returns — different input, different failure mode, its own
                consensus and round-trip check. Approximate by construction; the crop stays
                authoritative.
  axes.py       turning tick marks into a coordinate system: tick text from glyphs or text
                objects, the linear/log fit, and the right-hand axis. Everything else in
                digitize reads page points; this is what makes them mean a value.
  digitize.py   figure data recovery. VectorPathDigitizer reads born-digital chart data from the
                drawn vector paths (default on; near-lossless): lines, scatter (multi-series, split
                by marker style), bars on a common baseline (Digitization.kind), and MULTI-PANEL
                figures — every frame (rect path or assembled spines) that calibrates against its
                own neighboring ticks contributes series tagged in series_names; weak panels are
                skipped with a visible note. Handles figures embedded as form XObjects (LaTeX
                includegraphics) by composing the container transform chain. vlm_digitize (raster
                estimate, opt-in) with anchored prompts + malformed-reply salvage;
                vlm_digitize_consensus (--digitize-consensus): N samples aggregated per-bin by
                median over a shared x-domain, dispersion scaling confidence; scatter-like or
                non-aligning reads fall back to the best single read.
                vector_ocr_digitize (tier 1.5, model-free, default on): a journal that outlines
                figure fonts leaves vector curves but no tick text — curves stay exact vector
                paths, axes get OCR'd off the rendered crop (single-frame figures only).
  labels.py     a figure's printed text. figure_labels_* tiers: textlayer (born-digital, exact),
                ocr (scanned crop, model-free upright re-OCR, best of 4 rotations), figure_labels
                (--figure-labels vision read, consensus votes). extract_caption splits a 'Fig N.'
                caption out of that text. Split from digitize.py.
  calibrate.py  model-free raster-chart pre-scan (analyze_raster): orientation/deskew, axis
                calibration from pixels + OCR'd ticks, and an ambiguity measure that gates AND
                anchors vlm_digitize — a tangled scan (overlapping curves) emits a visible "not
                extracted" marker instead of an invented table; a calibrated one rides its measured
                axis ranges into the VLM prompt, and only an in-range, pixel-agreeing read clears
                the emit confidence floor. See docs/figure-to-text.md.
  structure.py  Section tree to file layout. Papers stay in one document; books split at
                top-level bookmarks and selectively expand Part-like chapter containers.
                It restores source-page order, supports a conservative chapter-heading
                fallback, and writes shallow root plus detailed local contents.
  chunks.py     section- and page-local retrieval chunks with source-page and asset pointers.
  bookmarks.py  read embedded PDF TOC via pypdfium2.
  outline.py    heading depth (from section numbering) + section kind.
  crops.py      which blocks get a crop and what the image then claims. `crop_path` versus
                `TableData.source_crop` is the load-bearing distinction: every table gets a
                source_crop to check against, and only an authoritative image gets crop_path,
                which routes the emitter to publish the image instead of the cells.
  render.py     pypdfium2 bbox crops → assets/ (Y-flip, per-page geometry, full-page fallback).
                full_page() renders whole scanned pages as verification rasters. svg_crop()
                (--figure-svg) exports a born-digital figure region as lossless SVG via
                pdftocairo — through a temp cropbox'd one-page PDF, because pdftocairo's own
                crop flags are silently ignored for SVG output.
  emit.py       Section tree → .md files + YAML front-matter; the file layout and index.
  render_block.py one block to one piece of Markdown, and the disposition that goes with it.
                This is where the accounting invariant is enforced: every branch returns a
                CoverageStatus with its text and none returns text without one, which is what
                makes accounted_for a check rather than a hope. Its flags say only what they
                can support — "not verifiable" where nothing could have judged, "undecodable
                fragment" where there was no prose to lose.
  emit_figures.py what surrounds a figure crop: caption, recovered labels, table cross-
                reference, and a born-digital chart's series as CSV and a redraw script.
                A digitization below the floor is written as `<stem>.withheld.csv`, not dropped.
  emit_math.py  making an engine's LaTeX safe to emit — closing what it left open, dropping
                spacing-command walls, carrying the printed equation number in as a `\tag`.
                Judges nothing; `confidence.assess_equation` and `--render-check` do that.
  tables.py     GFM table render, HTML fallback for spanning cells. `table_rows` is the
                one way to read a table's cells as rows: GFM where there is any, otherwise
                the HTML with its spans expanded (`html_rows`). `html_tables` reads one
                `<tr>` at a time and is only right for a table without spans.
  table_rebuild.py  born-digital glyph-truth for tables: grid rebuild from whitespace corridors
                (zero-crossing lanes, whole printed tokens per lane) plus row_bands (the same projection over y, so a subscript
                stays on its baseline) and engine_lane_bounds. glyph_grid/grid_markdown read a
                region into the engine's columns with measured rows — written as <block>.glyph.md
                beside the engine's grid, never as the emitted table. check_table_cells is the
                per-engine-cell glyph verification (verdicts + uncovered-ink strays) recorded as
                read-only evidence on TableData.cell_glyph_check during enrich; spacing_only
                verdicts are not flagged.
  table_grid.py the checks that read only the emitted cells and never the source: merged_cells,
                shifted_values, header_absorbed_data, stray_glyphs_in_numeric_column,
                decimal_separator_lost. Owns TableFinding. Stands at medium until the ink
                corroborates it — a signature in the text is a suspicion, ink is evidence.
  table_audit.py  the row-level failures check_table_cells cannot see, because a row the
                engine never created has no cell to verify. row_accounting projects the region's
                ink into rows and requires every value in a row band to reach a cell of the engine
                rows covering it (dropped rows, merged rows); audit_table joins it to
                table_grid's text-only findings. raster_row_findings covers the scanned case
                the glyph path cannot reach, off the table's own crop. running_text_findings is
                the one check with document scope, because one table cannot tell a swallowed
                running footer from its own spanning title; `audit_scanned_tables` and
                `audit_running_text_rows` are the two document-scope entry points, called
                from the pipeline because one needs the rendered crop and the other the
                other pages. Stored on
                TableData.grid_audit; becomes a CoverageFlag in emit. `corroborated` in that
                payload — the ink established the arrangement is wrong — is also what makes enrich
                keep the region's printed lines verbatim (TableData.printed_lines).
  document_metadata.py agent-facing document identity, semantic sections and references, with
                source observations kept separate from parser and registry evidence.
  doi_metadata.py optional DOI registry enrichment via CSL-JSON content negotiation; the raw
                response stays in the bundle and conflicts are recorded, not resolved.
  table_reader.py re-reads a table image with PaddleOCR-VL on a server and places each value by
                the rest of its row (`--table-reader-url`). Flags cells, never rewrites one.
  table_verify.py attaches independent-reader and external-reference evidence to extracted table
                cells. The independent reader is `table_reader.py` or Tesseract, run over the
                table's crop and aligned to the engine's rows. The OCR candidate is never
                rewritten; each JSONL record keeps the raw engine value beside the second
                reading.
  table_artifacts.py writes the inspectable table candidates and their audit headers
                (candidate/CSV/JSON/glyph-grid/printed-lines files).
  table_panels.py the machine-readable form of a repeated-panel table: one record per printed
                row, tagged with the panel it came from, plus the review signals that say
                where to look. Promotes nothing; the raw grid stays beside it.
  table_resolution.py chooses the consumer-facing value for a cell without discarding evidence:
                external references and reader agreement decide, format rules only diagnose.
  table_reference.py loads and compares semantic external references for table cells; a missing
                key is `no_reference`, never a disagreement.
  table_review.py local review sheets for calibrating numeric table cells — deterministic
                sampling, crops linked in place, completed sheets read back.
  row_locator.py locates table panels, rows and columns from projections alone, with no OCR
                tokens: the independent geometry check behind the raster row audit.
  panel_keys.py finding a row's key words inside one panel of a scanned page — the hard half,
                because on a repeated-panel table the same label appears once per panel and
                matching on text alone puts a value under the wrong element. Aligned panels
                use column bounds from the gaps between centres; the rest are localized
                against their own crop. A panel overlapping its neighbour is refused.
  line_reader.py conservative PP-OCRv6 evidence for table row keys. The recognizer runs in a
                separate environment; this emits hash-pinned inputs and accepts only matching
                returns.
  consensus.py  agreement scoring for repeated model reads of one crop, with different
                strategies for re-read prose and for re-read numbers.
  scan_deskew.py conservatively deskews textless pages before OCR; only a strong projection
                angle triggers a raster replacement, and geometry maps back.
  search.py     literal offline search over completed passage bundles, reading the stable
                passage interface rather than inventing an index.
  doctor.py     environment diagnostics for the engines and optional features.
  metadata.py   ranked local *title* evidence: embedded fields, front-page and repeated
                headings, running titles, early bookmarks, meaningful filenames. Selected,
                alternate, penalized and rejected candidates remain inspectable.
  authors.py    who wrote it. Two readings with different standards: an `Affiliations`
                heading bounds the region exactly and can drop the parts that are not names;
                a line chosen for sitting under the title cannot, so `_author_names` is
                all-or-nothing. It is NOT a name classifier — over 157 corpus title
                candidates it accepts 36, including `Attention Is All You Need`.
  grobid.py     optional GROBID enrichment (--grobid-url): header fields + every reference string
                parsed from TEI; fill-gaps-only merge (GROBID's header model can latch onto arXiv
                license boilerplate), raw TEI under data/, unreachable service degrades with a warning.
  reading_order.py  the one thing the rest of the verification layer is blind to by
                construction: word recall compares multisets and numeric conservation counts
                values, so a page whose columns the engine interleaves conserves everything and
                still reads as nonsense. Two mechanisms. page_findings reads geometry: columns
                come from where blocks' left edges cluster (a corridor search dies on an
                overhanging abstract), a block running into the next column separates the flow,
                and within a segment the printed order is column-major; blocks starting at no
                column start are set aside, not forced. ordinal_findings reads the document's own
                numbering: when a page's leading ordinals sort to an unbroken run, that run IS the
                printed order — no column model, no thresholds, and a page it convicts is high
                severity rather than medium. split_line_findings reports printed lines cut across
                several blocks, and keeps a group only when every piece occupies exactly one
                printed line (counted in the block's own region) — band overlap alone also
                describes two consecutive paragraphs. Informational because the detection is now
                exact but the judgement isn't (a masthead's `Received:` / date is also one line in
                two blocks). All three
                report the minimum number of blocks whose removal restores order, never the count
                of inverted pairs.
  coverage.py   tally block dispositions into a CoverageReport.
  quality.py    independent evidence-backed scorecard dimensions and engine-grade evidence.
  review.py     action/source-dependence classification plus sorted review.md and review.json.
  conservation.py block-to-Markdown word and number conservation, with source-dependent
                and expected-normalization categories kept separate from unexplained drift.
  run_readme.py the run summary a person reads, `README.md` inside the bundle. `profile.py`
                builds the numbers; this says what each one does and does not mean.
  pi_fonts.py   the signs AIP's Mathematical Pi fonts print, decoded from the font name
                because those fonts carry no Unicode map (`2` is a minus).
  plus_minus.py a `±` typeset as an underlined `+`: finds the `+` glyphs with a drawn rule
                of their own beneath them, and writes `±` only where every `+` in the
                region has one. The one repair here that reads a path instead of a glyph.
  profile.py    DocumentProfile (inventory + independent evidence-backed quality scorecard +
                text-sufficiency split, orthogonal to accounting; deprecated confidence field
                retained for compatibility) → profile.json (AI) + README.md (human run summary).
                build_profile / _sufficiency / write_profile / write_readme.
  engine_state.py serializes the engine-neutral pre-postprocessing state and reloads it
                through StoredEngine for parser-free derived versions, or through
                ResumedEngine to finish a run that died after its engine did.
  enrichment.py resolves completed bundles, reports cost-aware preflight counts, overlays
                source configuration, and runs selected optional stages.
  passages.py   stable block-addressed retrieval records with source, context, authority,
                review, asset, and tokenizer metadata.
  passage_split.py structure-aware prose, line, and GFM-table splitting.
  passage_tokenizer.py deterministic lexical counting or an explicit Hugging Face tokenizer.
  document_map.py outline.json hierarchy, file/passage ranges, hotspots, and source map.
  symbol_index.py conservative, section-local symbol definitions quoted from the source.

scripts/        87 dev harnesses (not shipped), 25.2k lines. `scripts/README.md` is the tour and
                the gate-vs-probe convention; the ones worth knowing by name:
                qa.py (labels-free regression vs tests/qa_baseline.json, and the staleness report),
                eval_table_audit.py (row/grid findings vs tests/table_audit_labels.json; --check
                gates on precision), eval_figure_axes.py (is a figure recoverable at all, vs
                tests/figure_axes_labels.json), eval_figure_values.py (are the emitted numbers on
                the printed chart, vs tests/figure_values_labels.json),
                eval_recall_precision.py / eval_reading_order_precision.py /
                eval_table_rows_precision.py / eval_symbol_precision.py (poppler as an independent
                adjudicator for the four checks with no labelled set — each documents the blind
                spot that makes it refuse rather than guess),
                eval_table_audit_cross_engine.py (a second engine over the same scans; its
                pre-registered claim was refuted and the docstring says why -- two engines
                OCR the same ink and recover the same *values* while arranging them
                differently, and arrangement is what the audit is about, so a value-multiset
                comparison is orthogonal to it. Also: Docling flags 127 of 138 tables on
                scans, leaving a control of ten, so its audit cannot be scored there at all),
                eval_metadata_precision.py (the DOI registry as the adjudicator for titles and
                authors; the request carries the DOI and nothing else, and the oracle is partial
                — a supplementary file prints its parent article's DOI, and a registry title
                carries the publisher's markup), eval_equations.py, eval_accuracy.py,
                agent_benchmark.py.
                qa.py reports the verification signals (flagged tables, reading-order and
                split-line pages, low-recall and accent-damaged blocks) as drift, never as
                invariants: a document is not worse for having its defects noticed. It keys
                the baseline on `source_sha256`, not the filename — a filename is whatever
                path a conversion was handed, and reconverting the corpus from each bundle's
                own `source.pdf` renamed every document to `source.pdf`, at which point the
                gate reported 30 documents "missing output" while their bundles sat in front
                of it and still exited 0. The same PDF also lives under two directories here,
                which one filename cannot tell apart and one hash can.
```
