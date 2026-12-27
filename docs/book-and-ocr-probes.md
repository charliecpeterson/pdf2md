# Book retrieval, reader checks and scan models

26 December 2026 · Development probes on `7c13c79` plus the accompanying fixes.
[Inputs, model revisions, counts and question outcomes](results/book-and-ocr-probes-2026-12-26.json)

Keep text retrieval and the existing scan adapter as defaults. Visual ranking
found evidence the text search missed. It also made a different mistake, and
the model still failed on several questions with the right page in front of
it. Paddle merits a second reading on difficult table crops. Retain the
original crop and require review of conflicting readings.

## What changed for readers

Adding section links expanded Markdown after the emitter had measured its
block offsets. Later audit warnings could split words or even a page marker.
One such warning landed inside the page 550 marker of Atkins. The emitter now
updates both ends of each affected span as it adds links.

Re-emitting the two books from the saved provenance and placing the same
reading-order and text-recall warnings gave the following counts.

| Book | Warnings | Started mid-line before | After |
|---|---:|---:|---:|
| Atkins | 90 | 75 | 0 |
| Introduction to Relativistic Quantum Chemistry | 81 | 36 | 0 |

The replay checked all 171 target strings against the block spans, allowing
for section links and footnote bullets. It used saved findings without running
a new parser. Existing Markdown remains unchanged until re-emitted.

Two more pages had text in the PDF and no individual Markdown marker or
passage attribution. Recognizable text from Atkins page 19 and Relativistic
Quantum Chemistry page 84 appeared in neighboring content. The reader now
lists unmarked pages and links straight to the PDF. All 1,630 pages had a
reader target in the replay, including these two fallbacks. All internal
fragment targets and inline image paths resolved. These checks establish
access, not paragraph boundaries or extraction accuracy.

The [timed reader study](reader-study.md) and [masked scan review](scan-evaluation.md)
still need independent participants.

## What the answer model could use

The [follow-up experiment](answer-support.md) checks primary blocks, tests
quoted spans and numbered excerpts, and compares two local answer models.

The [14 development questions](../tests/long_book_agent_questions.json)
cover two books, with one deliberate refusal. The PDF hashes match the
question bank. The available v1 conversions have different provenance hashes
from the older pinned runs. All conditions used the same saved passages.
This is a paired development comparison. The two kinetic-balance misses
motivated testing visual retrieval, and the mixed rule was selected after
seeing the first book's visual results.

| Selection | Labelled page supplied /13 | Labelled page cited /13 | Answer match /14 | Joint /14 | Prompt tokens |
|---|---:|---:|---:|---:|---:|
| Three lexical hits | 11 | 8 | 6 | 5 | 9,024 |
| Hits plus neighbors | 11 | 8 | 6 | 5 | 15,213 |
| Visual pages | 12 | 9 | 8 | 7 | 8,630 |
| Two lexical hits plus a new visual page | 13 | 10 | 7 | 6 | 8,514 |

A page counts if any labelled page occurs in a selected passage's source list.
A citation must also name that page. Joint success requires the existing
`score_answer` match plus that citation, or the required refusal with page zero.
Only visual selection elicited that refusal. The score cannot establish that
a quotation supports an answer. It rejects “2” for a label phrased as
“at least doubly degenerate” and can accept one phrase for a two-part answer.
Numeric labels do not grade units.

Visual ranking put page 193 first on both kinetic-balance questions and page
337 eighteenth on the fine-structure question. Mixed retrieval covered all
positive questions, but still missed the citation to Stanton and Havriliak.
Adding neighbors used 69% more prompt tokens without another joint success.
The remaining errors include tables, equations and figures. Check whether the
selected excerpts actually contain each answer before adding page joining or
a persistent image index.

Each prompt included at most 1,536 lexical tokens of excerpts with page
labels and zero images. The adjacent condition tries preceding passages and
then following passages after the three hits. Visual ranking scores every PDF
page rendered at 96 dpi with [ColModernVBERT](https://huggingface.co/ModernVBERT/colmodernvbert).
Text ranking picks one passage per selected page. Mixed selection takes the
first new page among the top three visual pages. No gold answer or page entered
the prompt or ranking. The local [Ollama chat API](https://docs.ollama.com/api/chat)
ran Qwen3 4B on the Mac with thinking off, temperature and seed zero,
8,192 context tokens and a 192-token output limit. Prompt tokens are the
reported model counts. Each pair alternated order by question.

The RTX 4090 took 72 and 228 seconds to encode and score 545 and 1,085 pages,
respectively, excluding rendering and model loading. The loader reported
unused projection weights. The separate Sentence Transformers dense layer
matched the base projection plus its LoRA update within 3.8e-9 maximum
absolute difference in float32, with identical bias. These single runs do
not estimate steady-state latency.

## OCR results

The [controlled fixture](../tests/scan_degradation_ground_truth.json) repeats
one 162-value table under twelve conditions. Shared alignment requires one
matching row key with six following values. A missing or ambiguous row counts
as refusal. Numbers below measure whole workflows on this layout.

| Workflow | Agree | Disagree | Refused |
|---|---:|---:|---:|
| MinerU 4.5.6 Basic, original | 1,784 | 28 | 132 |
| MinerU 4.5.6 Basic, deskew | 1,872 | 0 | 72 |
| [Earlier MinerU 3.4.4 hybrid, deskew](reader-and-scan-checks.md) | 1,926 | 0 | 18 |

Only pages 6, 7 and 12 rotated. Agreements changed by −6, +98 and −4
respectively. Version, tier and adapter differ across the two MinerU
workflows. The [4.5.6 release](https://pypi.org/project/mineru/4.5.6/)
and [tier guide](https://opendatalab.github.io/MinerU/usage/tiers/) informed
the isolated runs. Standard and higher tiers were not evaluated.

On the synthetic calibration PDF, Flash and Basic returned all 12 cells and
the caption. Both used normalized top-left coordinates in DocVortex middle
2.1. The largest table-body boundary error was 0.003 of the page dimension.
The parent region included the caption. Flash nested the note while Basic
returned it as separate text. These [native fixtures](../tests/fixtures/mineru4/)
test geometry and grouping. The shipping adapter now recognizes the actual
multiline 4.x version banner and refuses it before conversion.

[PaddleOCR-VL 1.8](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8)
matched 648/648 numeric labels on four 300 dpi Docling table crops from the
clean, 1°, 2° and combined pages. The corresponding Docling deskew grids
matched 521/648. Paddle received localized crops. This tests transcription
after localization and excludes header and unit correctness. Greedy decoding
reached EOS on every table. The loader warned about `mrope_section` and
kept distinct embedding and output weights. The first table took 44 seconds
and the other three took 14–15 seconds each, excluding model loading.

On the [separate cell set](../tests/numeric_table_labels.json), the archived
service matched 41/55, disagreed once and refused 13. Its exact model revision
is unknown. Re-reading the 46 hash-matched crops with Paddle 1.8 gave 44
matches, zero disagreements and two ambiguous numeric reads. Six row and
three column alignment failures prevented both readers seeing the other
nine cells. Five previous failures became agreements and two previously
correct cells became ambiguous. Do not silently replace a stored value.

A check for unintended rotations found none on the 23 fresh NIST pages or
12 matched textless Slater pages. The prepass skipped five matched Fischer
pages with text layers. These pages lack independent angle labels. The check
cannot estimate deskew recall. Unmatched historical excerpts were excluded.

## Reproduction

Use the project interpreter for scoring and rendering. Keep private model
replies, scans and rendered pages in scratch. The GPU environment used
Python 3.11, torch 2.14.1+cu130, Transformers 5.25.0, sentence-transformers
6.3.0 with image support, accelerate and peft. Cache both visual model
revisions listed in the results file. Use a separate environment for
`mineru[torch]==4.5.6`. The examples assume fresh output paths, a local
Ollama model matching the recorded ID and the named input directories.

```bash
py=.venv/bin/python
bank=tests/long_book_agent_questions.json
# BOOKS contains both documents under */v1. Repeat the book-specific commands
# for each BOOK directory, using a distinct RUN directory for each.
"$py" scripts/probe_book_evidence.py "$BOOKS" "$WORK/text.jsonl"
"$py" scripts/probe_book_warnings.py "$BOOK/v1" "$RUN/replay"
"$py" scripts/probe_visual_pages.py render "$RUN/images" "$bank" "$BOOK/source.pdf"
"$GPU_PY" scripts/probe_visual_pages.py rank "$RUN/images" "$bank" "$RUN/pages.json"
"$py" scripts/probe_book_evidence.py "$BOOKS" "$RUN/visual.jsonl" --visual "$RUN/pages.json"

"$py" scripts/probe_mineru4.py calibration "$WORK/calibration.pdf"
export MINERU_MODEL_SOURCE=huggingface MINERU_MODEL_ONNX_DEVICE=cpu OMP_NUM_THREADS=4
MINERU_FLASH_LAYOUT_CONFIDENCE_THRESHOLD=0 "$KIT" parse "$WORK/calibration.pdf" \
  --tier flash --format middle_json --output "$WORK/flash.json"
"$py" scripts/probe_mineru4.py check "$WORK/flash.json"
# Repeat with --tier basic. For the scan comparison, run the next pair on
# the original 12-page fixture and the PDF yielded by deskew_scanned_pdf.
CUDA_VISIBLE_DEVICES="" "$KIT" parse "$SCAN" --tier basic --format middle_json --output "$RESULT"
"$py" scripts/probe_mineru4.py score "$RESULT"

# ASSETS is the Docling --deskew --no-formula assets directory.
# CELLS contains the archived paddle-run.json, response files and crops.
"$GPU_PY" scripts/probe_paddle18.py read "$WORK/tables" --crops "$ASSETS"
"$py" scripts/probe_paddle18.py score "$WORK/tables"
"$GPU_PY" scripts/probe_paddle18.py cells "$WORK/cells" --crops "$CELLS"
"$py" scripts/probe_paddle18.py score-cells "$WORK/cells" --crops "$CELLS"
```
