# scripts/

Development harnesses. None of this ships: `pyproject.toml` packages `src/pdf2md`
only, and nothing here is imported by the library.

There are 83 of them, 24.2k lines — slightly more code than `src/` holds. That is
not sprawl, it is the project's actual asset. Every claim in `CLAUDE.md` and
`docs/` that carries a number was produced by something in here, and the 84 label
and corpus files in `tests/` are what those numbers are measured against. A
finding with no harness behind it is an opinion.

Pruning was considered on 2026-09-08 and rejected on the evidence: 55 of the 81
Python harnesses are exercised by a test in `tests/`, and of the rest only
`eval_digitize_ocr_gate.py` is named nowhere outside itself — and its results are
`docs/digitize-ocr-gate-*.json`. A harness whose measurement is still cited is
live code however long ago it last ran.

## What is here

| prefix | count | what it does |
|---|---|---|
| `eval_*` | 58 | scores one behaviour against labels, an independent reader, or a second engine |
| `benchmark_*`, `benchmark.py` | 2 | timing and end-use question answering, not correctness |
| `build_*` | 2 | generates a synthetic corpus with known ground truth |
| `mine_*` | 2 | finds candidate cases worth labelling by hand |
| `run_*` | 6 | drives an external tool (a reference implementation, a separate OCR env) |
| the rest | 13 | `qa.py` (the regression gate), bakeoff scoring, one-off preparation |

## The distinction that matters

**Gates** are re-run and must keep passing. `qa.py` over the corpus,
`eval_table_audit.py --check`, `eval_figure_axes.py --check`,
`eval_figure_values.py --check`. These have a `--check` flag or a committed
baseline, and a regression in them is a bug.

**Probes** answered a question once. Their finding is written down in `docs/` or
in the `CLAUDE.md` gotchas, and the harness is kept so the finding can be
re-derived rather than re-argued. A probe is not expected to be re-run, and it may
need a corpus that no longer exists on this machine.

If you are adding one, say which it is in the module docstring's first paragraph,
and if it is a probe, name the document that records what it found. A harness whose
finding is nowhere written down is the one thing here with no reason to exist.

## Before deleting

Check `git log --oneline -- docs/ CLAUDE.md` for the commit that cites it. If the
number it produced is still quoted anywhere, keep the harness: a quoted number
whose derivation has been deleted is worse than no number.

- `probe_value_witness.py` — probe. Asked whether the engine grid and the glyph-truth
  grid can be diffed to find wrong *values*. They cannot: both read the same glyph
  layer, so character corruption appears identically in each. Recorded in
  `docs/accuracy-improvement-notes.md`.
- `probe_missing_content.py` — probe. Pins completed bundles, compares full-page
  glyph geometry with represented regions, samples flagged and unflagged pages,
  conservatively downgrades repeated isolated edge furniture, and generates a
  local source-review sheet and descriptive label scores with finite-corpus
  worst-case bounds (not confidence intervals). Helpers
  `_missing_content.py` and `_missing_content_review.py` keep geometry and review
  rendering separate. Recorded in `docs/missing-content-pilot.md`; not a
  production omission detector or calibrated confidence gate.
- `probe_scan_omissions.py` — probe. Compares source-page Tesseract lines with
  local emitted text and authoritative content crops, preserving failures and
  unassessed lines. Produces a source-crop review sheet without editing the
  bundle. `_scan_omissions.py` holds the comparison policy. Recorded in
  `docs/scan-omission-pilot.md`; not an automatic repair or confidence gate.
- `prepare_scan_review.py` — review preparation. Validates frozen source and
  reader reports, reuses the page sampler and descriptive scorer, and generates
  a detector-masked human review sheet with blank labels. Refusals remain in
  the frame. Recorded in `docs/scan-evaluation-protocol.md`; it does not supply
  human adjudication or promote the detector.
- `probe_value_damage.py` — probe. Value and structural findings per table, split by the
  document-level text-layer verdict, over the 28 reviewed papers. Recorded in
  `docs/accuracy-improvement-notes.md`.
- `recount_table_findings.py` — re-applies the current cell-content detectors to
  already-converted tables. Findings in `provenance.json` were written by whichever
  version ran at conversion time, so this is how a count gets compared across a change
  to the check without reconverting.

## Reading and scan probes

- `probe_book_evidence.py` compares local answers and citations with a fixed
  evidence budget. `probe_visual_pages.py` ranks every rendered page.
- `probe_answer_support.py` checks whether answers cite the supplied passage
  and labelled primary block. `probe_rank.py` is the word-pair baseline.
  [Results and reproduction](../docs/answer-support.md)
- `probe_source_images.py` compares text with PDF crops and wider equation
  strips. `probe_paired_evidence.py` checks both answers when passages are
  retrieved, reversed or withheld. [Methods and results](../docs/visual-and-paired.md)
- `probe_linked_evidence.py` compares lexical ranking, content type, printed
  numbers and paragraph links for retrieving both an object and its discussion.
  [Inputs and reproduction](../docs/linked-evidence.md)
- `probe_reference_validation.py` replays the ranking on fresh papers,
  checks new dotted numbers with Poppler and measures lost discussion hits.
  [Inputs and results](../docs/reference-validation.md)
- `probe_caption_retrieval.py` masks caption links to check recovery and
  scores the unmasked passages with a reserved slot for a figure or equation.
  [Inputs and results](../docs/caption-retrieval.md)
- `probe_integer_labels.py` replays parser states and compares unique
  integer equation destinations with printed labels inside Poppler regions.
  [Inputs and results](../docs/integer-equation-labels.md)
- `probe_book_warnings.py` replays saved audit markers through the Markdown
  emitter and checks their target spans.
- `probe_mineru4.py` checks synthetic native output and scores the controlled
  scans. `probe_paddle18.py` reads and scores table and cell crops.
  [Results and reproduction](../docs/book-and-ocr-probes.md)
- `reader_study.html` is the offline [timed study recorder](../docs/reader-study.md).

- `eval_reader.py` checks multipage quote location, inspection crops and exact
  HTML row packing on the seven saved chemistry v2 bundles.
- `eval_granite_scans.py` runs a local MLX snapshot in a separate environment
  and scores selected page reads against the same cells as `eval_scan_degradation.py`.
  [Methods, commands and limits](../docs/reader-and-scan-checks.md)
