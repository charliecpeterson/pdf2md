# Options

Every flag `pdf2md convert` takes, and which ones a given PDF wants.
The [README](../README.md) has the five commands most runs need; this is
the rest.

## Options reference

Grouped by what they touch. All are flags to `convert`.

**Speed / defaults-off**
- `--no-formula` — skip equation→LaTeX (much faster; equations become image crops)
- `--no-scripts` — skip inline sub/superscript recovery
- `--no-digitize` — skip born-digital vector-chart data recovery
- `--no-figure-ocr` — skip the model-free upright re-OCR of scanned figures
- `--no-word-split` — skip the English word-resplit of OCR'd prose. A scan that does not read
  as English skips it already; use this for one too short to tell (under 50 words)
- `--no-page-images` — skip per-page verification rasters for scanned pages (saves disk)
- `--page-images-all` — capture a full-page image for every page (page-faithful capture: any
  answer can be checked against the source image; ~100–300 KB disk per page)

**Scanned-document OCR** (vision flags need the `describe` extra + an endpoint)
- `--tables-only` — hunting one table: skip formula enrichment, chart digitization and
  figure OCR. Table cells, audits and crops are unaffected. Measured at 27% off a 28-page
  scan; the parse dominates, so it trims rather than transforms
- `--engine mineru` — use MinerU's native structure for scans and difficult tables/equations
- `--engine auto` — Docling for a born-digital document, MinerU for a scan where its
  executable is configured and installed. The decision reads the PDF's own text layer
  through `GlyphIndex`, so a digitised scan carrying someone else's OCR is still a scan;
  a plain text-presence test calls a 99-page overlay scan 0% scanned. Never fails a run
  over an absent optional engine: it warns and uses Docling. In directory mode the
  decision is made per document, so the batch does not share one engine.
- `--engine marker` — use Marker, the best-reading option; needs `--marker-executable`, and
  an inference server for its better modes (see Installation)
- `--marker-mode MODE` — how much of each page a model reads. `vllm` reads all of it and
  scored best (80.4% on olmOCR-bench); `balanced` only tables, mathematics and scans
  (78.8%); `fast` and `no_ocr` need no server and read worst. `auto`, the default, leaves it
  to Marker: `balanced` with CUDA, `fast` without
- `--mineru-executable PATH` — MinerU CLI in its separate environment
- `--table-reader-url URL` — compare numeric table cells with PaddleOCR-VL on an
  OpenAI-compatible server (see Installation); never replaces values. Worth running on any
  scanned table whose digits matter: [what it found](gotchas/tables.md)
- `--table-ocr-executable PATH` — the same comparison with Tesseract, which needs no GPU
  but disagrees with nine times as many cells, most of them correctly read
- `--table-reference CSV` — compare normalized cells with a semantic external reference
- `--grobid-url URL` — enrich title/authors/abstract/DOI and parse all reference strings via a
  running GROBID service (e.g. `http://localhost:8070`); fills gaps in the heuristic metadata,
  writes the raw TEI under `data/`, and degrades to heuristics with a warning if unreachable
- `--metadata-online` — resolve a locally extracted DOI to CSL-JSON, retain the raw registry
  record, and merge structured citation fields with local evidence
- `--ocr-page-vlm` — transcribe each scanned page as one Markdown block (one call/page)
- `--force-ocr` — ignore a bad embedded text layer and re-OCR page images; every engine
  honours it (Docling full-page OCR, Marker `--strip_existing_ocr`, MinerU `-m ocr`)
- `--deskew` / `--no-deskew` controls fine straightening of textless pages before
  structured OCR. The default is on for MinerU and off for Docling. In TOML set
  `deskew_scans` to true or false to override it. Marker is unaffected.
  [Controlled scan comparison](reader-and-scan-checks.md)
- `--transcribe` — re-transcribe image-backed equations with local math-OCR (Surya; `transcribe` extra)
- `--render-check` — render each image-backed equation's LaTeX and compare ink layout against its
  source crop as review evidence (`eqrender` extra; targets scanned pages where no text layer exists)

**Figures & charts**
- `--digitize-vlm` — also estimate data from raster/scanned plots (approximate, low confidence)
- `--digitize-consensus N` — sample `--digitize-vlm` N times per figure and keep the per-bin
  median curve, scaling confidence by across-draw dispersion (one extra model call per vote)
- `--figure-labels` — vision read of a figure's printed labels/legend/axis titles
- `--figure-svg` — export born-digital figures as lossless SVG (needs poppler)
- `--describe` — vision description beneath each figure/table/equation crop

**Vision-model selection**
- `--vlm-model NAME` — model for `--describe` figures and plot reasoning (default `qwen3-vl:8b`)
- `--vlm-ocr-model NAME` — OCR-tuned model for dense tables/equations (e.g. `glm-ocr`)
- `--ocr-consensus N` — re-read each figure label N times, flag numeric disagreements
- `--config FILE.toml` — set `vlm_base_url`, `vlm_api_key`, timeouts, and any other config field

**General**
- `--engine docling|mineru` — parser backend (default `docling`)
- `--out DIR` / `-o` — output root (default `./out`, or `PDF2MD_OUT`)
- `--passage-max-tokens N`: cap each contextualized retrieval passage (default 512)
- `--passage-tokenizer lexical|hf:MODEL_OR_PATH`: use the offline deterministic
  counter or the exact Hugging Face tokenizer for the downstream embedding model.
  A model name may download tokenizer files on first use; a local path stays offline.
- `--force` / `-f` — re-convert even if cached (new `v<n>`, never overwrites)
- `--verbose` / `-v`

Other subcommands: `pdf2md doctor [--probe-vlm]`,
`pdf2md list [--out DIR]`,
`pdf2md enrich <document> [--equations] [--charts] [--descriptions] [--table-reader-url URL] [--dry-run]`,
`pdf2md coverage <pdf> [--out DIR]`,
`pdf2md compare-runs <before-version> <after-version> [--json]`,
`pdf2md review-tables <version-dir>`,
`pdf2md prune --keep N [--dry-run]`,
`pdf2md pack <document-or-library> [--out DIR] [--remove]`, `pdf2md unpack <zip> [--out DIR]`,
`pdf2md version`, `pdf2md models pull [--local-dir DIR]` (offline/reproducible
model snapshot).

## Which options for which PDF

Start from the row that matches your document. Most feature flags can be
combined, but choose one scan parser path: MinerU preserves element structure;
`--ocr-page-vlm` replaces each page with one Markdown block. Configuration
validation rejects using both together.

| Your PDF | Command | Why |
|---|---|---|
| Born-digital paper (the common case) | `convert paper.pdf` | Defaults already do LaTeX, scripts, and chart digitization. |
| Large book / equation-light doc, want speed | `convert book.pdf --no-formula` | Skips the slow equation→LaTeX pass (10–60× faster); equations stay as cropped images. Add `--no-scripts` to shave a little more. |
| Scanned document (best structured quality) | `convert scan.pdf --engine mineru --mineru-executable env/mineru/bin/mineru` | MinerU won the labelled scan, table, and equation cases. It runs in a separate environment; pdf2md re-renders the source crops and rejects unverified chart data. |
| Scanned document (whole-page Markdown) | `convert scan.pdf --ocr-page-vlm --vlm-ocr-model glm-ocr:q8_0` | Reads prose and equations accurately through an endpoint, but stores each page as one Markdown block rather than separate table/equation elements. |
| Scanned document (no endpoint / offline) | `convert scan.pdf` | Falls back to built-in RapidOCR + word-resplit. Good enough for clean scans. |
| PDF whose own text layer is bad OCR (`?3astman`) | `convert old.pdf --force-ocr --ocr-page-vlm --vlm-ocr-model glm-ocr:q8_0` | Ignores the poisoned text layer and re-OCRs the page images. |
| Scanned **non-English** doc | `convert scan.pdf` | The English word-resplitter detects this and stays out of it. Add `--no-word-split` only for a scan under 50 words. |
| Charts you want as data (born-digital) | `convert paper.pdf` (already on) | Vector charts ship a CSV + matplotlib repro script. Add `--digitize-vlm` to also estimate raster/scanned plots (approximate). |
| Figures whose printed labels matter | add `--figure-labels` | Vision read of axis titles, legends, peak labels. Needs endpoint. |
| Vector diagrams/schemes you want lossless | add `--figure-svg` | Exports SVG beside each born-digital figure's image. Needs poppler. |
| Want AI descriptions under each crop | add `--describe` | Labelled vision description; the crop stays authoritative. A bigger model (`--vlm-model qwen3-vl:32b`) reads embedded text better. |

Model tips for the vision paths: use an **OCR-tuned** model (`glm-ocr`) for
`--ocr-page-vlm` and dense-table crops — it is faster and more exact
than a general VLM (which can take minutes per page). Use a **general** VLM
(`qwen3-vl`) for figure descriptions and plot reasoning. `--vlm-ocr-model` lets you
set the OCR model for tables/equations while `--vlm-model` handles figures.

## Recipes

Copy-paste starting points for the common cases.

```bash
# Born-digital journal paper — nothing to configure
uv run pdf2md convert paper.pdf

# Large / equation-light book, want speed (equations stay as image crops)
uv run pdf2md convert book.pdf --no-formula --no-scripts

# Scanned book or textbook, best structured quality (MinerU stays in its own environment)
uv run pdf2md convert scan.pdf --engine mineru --mineru-executable env/mineru/bin/mineru

# Best reading quality, including inline mathematics (Marker, needs its server)
uv run pdf2md convert paper.pdf --engine marker --marker-mode vllm \
  --marker-executable env/marker/bin/marker_single

# Endpoint-only alternative: accurate page Markdown, but no separate equation/table blocks
uv run pdf2md convert scan.pdf --ocr-page-vlm --vlm-ocr-model glm-ocr:q8_0

# Same, but the PDF carries a *bad* embedded OCR text layer you want ignored
uv run pdf2md convert old-report.pdf --force-ocr --ocr-page-vlm --vlm-ocr-model glm-ocr:q8_0

# Scanned, no endpoint available — falls back to built-in RapidOCR
uv run pdf2md convert scan.pdf

# Figure-heavy paper: extract chart data + printed labels, describe the rest
uv run pdf2md convert figures.pdf --figure-labels --describe --vlm-model qwen3-vl:32b

# Batch a directory (one bad PDF never aborts the run)
uv run pdf2md convert ~/papers --out ~/library
```

A long scanned run (hundreds of pages) is resumable. Page transcriptions are cached
by model, endpoint, prompt, generation settings, and page image, so re-running after
an interruption picks up where it stopped without reusing an incompatible read. Equation
transcriptions, chart reads, figure labels, and crop descriptions use the same region-level
rule. Each successful model result is written atomically when it finishes. Run
it in the background. Progress is written to stderr by default: pipeline stages include
elapsed time, while MinerU and table verification include completed, total, remaining,
and an ETA once enough work has finished to estimate one. The source read is the one
stage that can run for hours with nothing to count: docling's own page counter measures
pages handed to its pipeline, and its queue holds 100, so on any shorter document the
count saturates within seconds. Its heartbeat therefore reports **CPU consumed since the
previous beat** — `docling is working through all 78 pages; 59s CPU in the last 60s` — so
a working parse and a wedged one differ in the log rather than only in `top`. Past a
hundred pages the counter starts tracking the work and the beat adds pages and an ETA.
`--verbose` also includes the underlying engine diagnostics.

### Libraries on a network drive

Every crop is a file, and a network drive charges for each one: 135 crops took 5.8 s to read
where the same bytes in one file took 0.3 s. `pdf2md prune --dry-run` lists the old versions,
which held about half the space in the library measured. Check what it lists before running it
for real: the newest version is kept whichever engine made it. `pdf2md pack` then writes one
zip per document, which also suits backups and cluster file quotas.

`pack` reads the finished zip back and compares it with the directory. `--remove` deletes the
directory only after that. A packed document has to be unpacked before `find`, `reader` or
`enrich` can use it: `find` on a library says how many it skipped, and `convert` starts over
if it finds only the zip.

### Hardware, threads, and running more than one convert

There is no `--jobs`: one `pdf2md convert` works through its documents one at a time,
and a batch is parallelised by running several processes. That is safe on one output
root, including on the same PDF, because a `v<n>` directory is allocated by creating it
— two runs cannot land in one version, they take adjacent numbers. `prune` also skips a
version a live run is holding. What is *not* shared is the model load: every process
loads its own copy of Docling's models and wants a core or two, so on a machine you
share with other work, size the process count and the thread cap together.

| Knob | Where | Notes |
|---|---|---|
| Accelerator device | `device = "auto"` in a `--config` TOML | `auto` \| `cuda` \| `cuda:N` \| `mps` \| `xpu` \| `cpu`. There is no `--device` flag, and `DOCLING_DEVICE` is **ignored** (pdf2md passes the configured value explicitly, which wins over the environment). |
| CPU threads | `OMP_NUM_THREADS` or `DOCLING_NUM_THREADS` in the environment | Honoured, via Docling's own settings — pdf2md does not set `num_threads`, so the environment is what decides. Default is **4**. This is the knob for staying out of the way of a long job on a shared box. |

`pdf2md doctor` reports which device this machine will actually use before anything is
copied to it:

```
[ok      ] accelerator device: mps (device = auto)
```

A configured device the host cannot provide is an `ERROR` there rather than a failure
hours into a run, and an explicit choice that silently resolved to something else is a
`warning`. The resolved device is also logged once per run (`docling runs on cuda:0
(device = auto)`) and recorded in `provenance.json` under `run_inputs.engine.device`,
because the layout detector makes marginally different calls per device — which means
bundles built on CUDA and on MPS are not interchangeable, and do not share a cache entry.

### Add enrichment after conversion

A completed bundle can receive optional model-backed evidence without running its layout
engine again:

```bash
# Make a fast, useful base bundle for a large book
pdf2md convert book.pdf --no-formula

# Add one or more expensive stages later
pdf2md enrich book.pdf --equations --dry-run
pdf2md enrich book.pdf --equations
pdf2md enrich out/book-a1b2c3d4/v1 --charts --descriptions
pdf2md enrich paper.pdf --metadata

# Check the digits of scanned tables against a second reader; the table values stay as they are
pdf2md enrich scan.pdf --table-reader-url http://127.0.0.1:8118/v1
```

`enrich` accepts the original PDF, its document directory, or a completed `v<n>` directory.
When given a PDF outside the default output root, pass the same `--out` used for conversion.
It prints the page count and stage-specific work before starting: image-backed equations and
existing transcriptions, figures with accepted data and remaining model candidates, and eligible
description crops with existing descriptions. Add `--dry-run` to stop after this report. Dry runs
do not create a version or cache file. Large documents also get a warning that model-backed work
may take hours.

Every enrichment run writes a new `v<n>` and leaves its source version unchanged. The new
provenance names the source version, source-provenance hash, base-state hash, selected stages,
effective configuration, model settings, prompt/cache schema, and pdf2md implementation hash.
If an optional model or client is unavailable, the command fails before changing the completed
source bundle. A partial target has no `provenance.json`, so it never counts as complete; the
next run safely reuses its completed region-cache entries.

Endpoint failures after work starts produce a usable version marked `PARTIAL ENRICHMENT` rather
than hiding the missing evidence. That version remains available for reading and comparison, but
it does not satisfy the run cache. After fixing the endpoint, repeat the same command. pdf2md
creates a new version, reuses each successful region result, and calls the model only for cache
misses. The generated README and provenance retain the exact failed-call count.
