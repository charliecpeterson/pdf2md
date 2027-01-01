# pdf2md

Auditable PDF-to-Markdown bundle converter (library + CLI), using Docling by
default, MinerU for scans (`--engine auto` picks it), and Marker as a second
external-CLI engine. It adds logical-section splitting,
bibliographic front-matter, figure crops, and a per-document coverage audit that
enforces "nothing silently dropped." The README is the user-facing tour; this
file is for working *on* the code.

This is a rebuild of an abandoned MCP server (the old `docsmcp`). `README.md` is
the source of truth for current product scope, design, methods, and user-facing
behavior. Candidate accuracy work and experiment status live in
`docs/accuracy-improvement-notes.md`; the completed 2026 quality, performance, and
ingestion workstream is recorded in `docs/archive/quality-and-ingestion-plan.md`; the earlier
rationale and decision log remain in `docs/archive/PROJECT_PLAN.md`.

## Run and develop

```bash
uv sync
uv run pdf2md convert /path/to.pdf            # convert (see README for flags)
uv run python -c "from pdf2md.pipeline import convert_file; print(convert_file('x.pdf').coverage)"
uv run pytest                                 # fast unit/snapshot tests (no Docling)
uv run pytest -m integration                  # opt-in: runs real Docling (slow)
```

The fast test suite never invokes Docling or downloads models; it drives the
pipeline stages with synthetic `EngineResult`/`Document` fixtures. The
`integration` tests run real Docling and are skipped unless selected. They convert
the PDF `PDF2MD_TEST_PDF` names, or the nine committed fixtures when it is unset;
`.github/workflows/engine-smoke.yml` runs them weekly and on any change to the
lockfile or an adapter. That is a smoke test, not the upgrade gate: only one of the
nine fixtures is in `tests/qa_baseline.json`, so whether a dependency bump changed
what the corpus reads as is still `scripts/qa.py --check` on a machine that has it.

## Where things are

`docs/module-map.md` says what each module owns and why. The short version, in
pipeline order under `src/pdf2md/`:

| | |
|---|---|
| Entry | `cli.py` (convert, enrich), `cli_inspect.py` (everything that reads), `pipeline.py`, `stages.py`, `finalize.py` |
| Identity and storage | `schema.py`, `config.py`, `cache.py`, `run_identity.py`, `engine_state.py` |
| Engines | `engines/`: `docling.py`, `mineru.py`, `marker.py` behind `base.py`; `select.py` is `--engine auto` |
| Text repair and measurement | `enrich.py`, `normalize.py`, `scripts.py`, `legibility.py`, `plus_minus.py`, then `recall.py`, `conservation.py`, `reading_order.py` |
| Tables | `tables.py` and `table_*.py`; `table_audit.py` and `table_grid.py` find structural errors |
| Figures | `figure_passes.py`, `digitize.py`, `digitize_vlm.py`, `axes.py`, `calibrate.py`, `labels.py`, `visual.py` |
| Equations | `confidence.py`, `emit_math.py`, `transcribe.py` |
| Output | `structure.py`, `emit.py`, `render_block.py`, `passages.py`, `profile.py`, `review.py`, `run_readme.py`, `reader.py` |
| Reading it back | `search.py`, `document_map.py`, `doctor.py` |
| Metadata | `metadata.py` (titles), `authors.py`, `doi_metadata.py`, `grobid.py` |

`scripts/` holds development harnesses, not shipped code. `scripts/README.md` is the tour.

## Conventions

- `doc_id` is the SHA-256 of source bytes. New document directories use
  `out/<readable-source-name>-<doc_id-prefix>/v<n>/`; the prefix starts at eight
  characters and extends on collision. Existing hash-only directories remain readable.
- A completed version is reused only when its run fingerprint matches and its optional
  model work is healthy. `force=True`, a changed run fingerprint, or a matching partial
  enrichment creates a new `v<n>`; `latest_version()` is what readers use.
- The run fingerprint includes the **resolved** device, not the configured one, so a bundle
  built on CUDA is never reused for an MPS run.
- `provenance.json` is the on-disk source of truth; `.md`/`assets` are derived.
- The **accounting invariant** is the project's foundation: every detected block
  lands in the output as text, table, LaTeX, crop, or a visible marker. `emit.py`
  sets each block's `coverage_status`; `CoverageReport.accounted_for` is the
  check. Completeness, review status, and text sufficiency are separate signals.
- The engine seam is load-bearing: only `engines/docling.py` and its crash probe
  may run Docling (`models.py` imports its model downloader and nothing else), and
  MinerU and Marker stay behind their external CLI adapters. Everything downstream sees
  pdf2md types, so parser dependencies remain contained.
- Dataclasses + `asdict` everywhere; no Pydantic. New schema → `schema.py`.
- stdlib `logging` under `pdf2md.*`, never `print`. NullHandler in the library.
- Soft ~700-line file ceiling. Don't recreate the old project's God-files.
- `output format` is a versioned contract: bump `FORMAT_VERSION` in `schema.py`
  when front-matter keys or the file layout change in a parser-breaking way.

## Before you change something

Each file below is a list of rules with the measurement that produced each one. Read
the one for the area you are touching: most of these were learned by shipping the
mistake, and several obvious-looking fixes in them were measured and rejected.

| Changing | Read | The one that bites |
|---|---|---|
| An adapter, scans, page geometry | [engines-and-scans](docs/gotchas/engines-and-scans.md) | Docling boxes are bottom-left origin except table cells, which are top-left and flipped in the adapter. Do not flip again elsewhere. |
| Tables, their audit, their artifacts | [tables](docs/gotchas/tables.md) | `crop_path` on a table means the image replaces the cells. `TableData.source_crop` is only something to check against. |
| Versions, resume, devices, progress | [running](docs/gotchas/running.md) | Nothing in `build_passages` may raise on a property of the document: it runs last, so a raise costs the whole parse. |
| Equation confidence or emission | [equations](docs/gotchas/equations.md) | A page whose text layer is scrambled cannot judge an equation, so its disagreement is not evidence. |
| Chart data, labels, axes | [figures](docs/gotchas/figures.md) | Withhold when the axis cannot be calibrated. The crop stays authoritative at every tier. |
| Recall, symbols, conservation | [recall-and-conservation](docs/gotchas/recall-and-conservation.md) | Normalize both sides the same way, or the metric reports its own artifacts. |
| Reading order | [reading-order](docs/gotchas/reading-order.md) | Poppler follows the content stream, so it agrees with the defect it is asked to judge. |
| Fonts, ligatures, OCR word repair | [text-and-fonts](docs/gotchas/text-and-fonts.md) | Repair only on evidence from the document itself. |
| Titles and authors | [metadata](docs/gotchas/metadata.md) | `_author_names` is not a name classifier. |

Add a new rule to the matching file with its number, not here. `tests/test_agent_docs.py`
holds this file to a size an agent can load every session.
