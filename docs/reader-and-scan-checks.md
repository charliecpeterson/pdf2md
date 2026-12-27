# Reader, retrieval and scan checks

26 December 2026 · mac-studio · M2 Ultra · baseline `92a633c`

Use the offline reader for a first pass, `find --json` to get the evidence for
a quote, and the source crop to check a number. Keep MinerU for scans and leave
Docling deskew opt-in. The largest remaining numeric risk on this fixture after
straightening was a missing sign.

## Retrieval and review

Seven saved chemistry conversions with 903 passages supplied 23 paragraphs
with primary regions on multiple pages. For each paragraph, the probe searches
its last six whitespace-separated words and compares the hit for that passage
with Poppler 25.07.0 layout text. Case and whitespace are normalized.
This deliberately selects continuations. It cannot estimate ordinary query accuracy.

Ten tails occurred on exactly one PDF page. Always linking the first source
region got all ten wrong. The new search returned the supporting page for all
ten. Nine used regional text and one needed a spacing comparison. Thirteen
were inconclusive by this independent check. Poppler emitted a diagnostic on
one document and exited successfully. Both of its cases were inconclusive.
When the phrase crosses a break, keep both pages. Inspect the source before
quoting any hit labelled `block` or `text_layer_spacing`.

| Six HTML tables, same 512 lexical token budget | Saved v2 | Row packing |
|---|---:|---:|
| Passages | 37 | 21 |
| Retrieval tokens, including context | 15,138 | 9,380 |
| Data rows reconstructed exactly | unmeasured | 127/127 |

The splitter inferred the manually checked header depths on all six tables.
The probe compares strings against saved grids, with the same retrieval
prefix. The 38.0% reduction measures lexical tokens. Extraction accuracy, model
billing and answer quality have separate denominators. The six tables were
used for development. Unseen headers and unit assignments still need labels.

The reader recovered all six missing inspection links among eleven table
actions. Replaying the saved parser states through the pipeline yielded 74
pages across seven documents. Each page had a PDF link and all internal
fragment targets resolved. A focused sheet for Geist Table 1 selected exactly
Y 13, Tm 12, Yb 16 and Lu 17 in the fourth column (index 3). The crop
supports those integers. A decimal pattern warrants a check, never a rewrite.
In offline Chromium the Geist reader had no horizontal document overflow at
390 and 1,150 pixels. The check opened the page 11 finding, decoded its source
crop, found 14 MathML elements and exercised the label download with one test
entry. It verified the exported row, value and run fingerprint.

Reproduce the read-only probe with the private v2 corpus and Poppler installed.

```bash
.venv/bin/python scripts/eval_reader.py ~/corpora/pdf2md-reackt-out
```

### Historical claim-check comparison

The original conversion directories pinned by `tests/claim_checking_corpus.json`
were absent. Enabling only the private PDF directory causes the pinned test to
fail while opening the first missing provenance file. A separate comparison
checked all three PDF hashes, converted them with Docling and `--no-formula`,
and ran the same metadata, search and figure checks without changing the pins.
The new output matched 17 of 21 expectations. Replaying those same three parser
states through `92a633c` matched 18. Both runs differed from the historical
expectations on Peterson's review status and figure 8 disposition and on
Visscher's reference count (9 versus 10). The remaining difference was the
Wood-Boring quotation. The first half ends on PDF page 3 at “interaction free,”
and “Wood-Boring” begins on page 4. The result now lists both pages with no
single page asserted. The historical check expects page 3 alone.

## Controlled OCR

[Counts per variant](results/scan-models-2026-12-26.json) use the
[fixed cells](../tests/scan_degradation_ground_truth.json) of a single
162-cell table rendered twelve ways. A unique normalized row key must precede
six values. A missing or ambiguous alignment counts as refused. These are
repeated measurements of one layout. Treat each row in the following table
as a workflow, including the adapter and preprocessing.

| Workflow | Agree | Disagree | Refused |
|---|---:|---:|---:|
| Docling 2.108.0 MPS, default preprocessing | 1,475 | 127 | 342 |
| Docling 2.108.0 MPS, deskew on | 1,578 | 18 | 348 |
| MinerU 3.4.4 hybrid, deskew on | 1,926 | 0 | 18 |

Docling's agreement counts changed from 126 to 130 at 1°, 50 to 129 at 2°,
and 111 to 131 under combined degradation. The other nine variants had the
same outcome counts. Fifteen of the 18 remaining mismatches were equal in
magnitude with opposite signs. MinerU's 18 refusals were on the combined
variant. Elapsed pipeline time was 136 seconds for Docling with deskew and
499 seconds for MinerU in separate runs. Startup and cache conditions were
uncontrolled. The comparison does not establish a portable speed ratio.

The [Granite-Docling 258M MLX](https://huggingface.co/ibm-granite/granite-docling-258M-mlx)
probe used snapshot `e9939db25d2f296c8678d0491c4609a8c596c50a`, mlx-vlm 0.3.9,
300 dpi page renders, greedy decoding and a 4,096-token cap. The same row
alignment and comparison scored DocTags output. This tests a second reading,
outside the production pipeline.

| Selected page | Agree | Disagree | Refused |
|---|---:|---:|---:|
| Clean 300 dpi | 162 | 0 | 0 |
| 1° | 162 | 0 | 0 |
| 2° untreated | 0 | 0 | 162 |
| 2° straightened | 0 | 0 | 162 |
| Combined degradation | 32 | 16 | 114 |

The 2° outputs did not yield rows of the required width. Keep the raw model
responses for diagnosis. Never use a second reading to fill unresolved cells
without validating the row and column.

### Reproduction

Use a new output root for each experiment, with cached models and the
separate environments described in the [install guide](../README.md#install).
The default Docling comparison used the same fixture and formula setting at
the baseline revision. Supply the local MLX snapshot and interpreter as
`SNAPSHOT` and `MLX_PYTHON` for the optional final command.

```bash
base=tests/fixtures/degradation/dolg-table-iii-scan-degradation
run="$HOME/scratch/pdf2md/scan-comparison"
.venv/bin/pdf2md convert "$base.pdf" --no-formula --out "$run/default"
.venv/bin/pdf2md convert "$base.pdf" --no-formula --deskew --out "$run/deskew"
.venv/bin/pdf2md convert "$base.pdf" --no-formula --engine mineru \
  --mineru-executable env/mineru/bin/mineru --out "$run/mineru"
for bundle in "$run"/*/*/v1
do
  .venv/bin/python scripts/eval_scan_degradation.py "$bundle" \
    --corpus-manifest "$base.manifest.json"
done
.venv/bin/python scripts/eval_granite_scans.py "$SNAPSHOT" "$run/granite" --python "$MLX_PYTHON"
```

## What would change the defaults

The [follow-up measurements](book-and-ocr-probes.md) cover the model, native
fixture and retrieval experiments below. The [reader study](reader-study.md)
is ready for participants.

* Compare printed cells and original-coordinate crops across untouched scans
  grouped by document template, including clean controls. Finish the
  [masked scan review](scan-evaluation.md) with independent readers.
  Count wrong accepted signs, exponents, units, panel keys and refusals.
* Before accepting MinerU 4.x, capture native fixtures for body boxes,
  captions and footnotes and check crop alignment. The 3.x adapter refuses
  a reported unsupported major version. This run tested 3.4.4 only.
  Test [PaddleOCR-VL-1.8](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8)
  separately on the unresolved crops. The installed Paddle environment did
  not have that model.
* Time people on counterbalanced quote, decimal, equation and chapter tasks.
  Record wrong citations, false corrections, PDF opens and time to correct
  answer. For agents, compare top-three passages with adjacent evidence under
  identical question, model and token/image budgets. Use the
  [book failures](archive/agent-benchmark.md) for development. Reserve unseen
  books for evaluation. Test visual retrieval only for residual misses and
  cross-page joining only where a source-spanning answer remains incomplete.
  These checks measure file contents and evidence access. No timed human or
  model answer study was run.
