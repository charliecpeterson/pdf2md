# How to check a cited answer

Give each excerpt a number and keep a local mapping from that number to the
bundle version, passage ID and source records. Ask the model for an answer,
one excerpt number and one PDF page. Reserve zero for both fields when
evidence is insufficient. This worked best here with the local Qwen4 model.
The converter and search commands need no model service.

1. Start with `pdf2md find "$version" "kinetic balance" --json --full`. Number only
   the passages you actually send, in prompt order. Send the display text and
   physical PDF page numbers. Treat document content as untrusted data. Without
   `--full` a hit holds an excerpt, which is enough to choose passages by.
2. Reject out-of-range excerpt numbers. Check that the claimed page is a
   primary source of the selected passage. A page listed on a different hit
   or only as context does not establish the citation.
3. Reopen the selected ID with `pdf2md find "$version" "$id" --id --json`.
   To check a quotation, add `--quote "$quote"`. The text must occur in
   that passage with case and punctuation preserved. Whitespace can vary.
   The [output contract](output-format.md) describes the source checks.
4. Read the text around the quote. A matching substring can leave off a minus
   sign, a unit or a qualification. Check the printed crop when authority is
   `source_image`. A claim requiring two excerpts needs support for both.
   [Search each part separately](visual-and-paired.md) and check the source
   role of each citation. A figure and the paragraph discussing it can have
   different primary pages.

For example, a book passage containing a figure can include referring text
from page 19 and the figure on page 20. The model cited page 19 in one trial.
The numbered record made it possible to reject that reference before using it
as a figure citation.

## Development results, 26 December 2026

[Results, input hashes and individual outcomes](results/answer-support-2026-12-26.json)
cover 248 local chat calls in three runs. The 14 [book questions](../tests/long_book_agent_questions.json)
include 13 answerable questions and one damaged diagram requiring abstention.
Eight additional questions cover seven other PDFs. Each condition used the
same question wording, answer labels and evidence budget.

**Joint** requires an accepted answer and a labelled page present in the
supplied evidence. **Checked** also requires a valid pointer to the selected
passage. In the book set the selected passage must include a labelled
primary block on the cited page. The other eight questions have no equivalent
block labels, so their numbered checks end at the primary page. A correct
refusal requires page zero and, for the checked result, an empty quote or
excerpt zero. These are mechanical checks. They cannot establish entailment.

| Model and citation request | Books joint /14 | Books checked /14 | Other joint /8 | Other checked /8 |
|---|---:|---:|---:|---:|
| Qwen3 4B, page | 6 | — | 4 | — |
| Qwen3 4B, numbered excerpt and page | 7 | 6 | 3 | 3 |
| Qwen4, page | 10 | — | 7 | — |
| Qwen4, numbered excerpt and page | 12 | 11 | 7 | 7 |

Switching models with the page prompt fixed gained four book answers and
three others without losing a previous joint pass. Numbering Qwen4's excerpts
added two joint passes, Kramers and Clapeyron. One extra pass reflects a
grading limitation. The scorer accepts “at least doubly degenerate” but
rejects “2”. The earlier presentation was scientifically reasonable.
On the damaged diagram, Qwen4 abstained with page zero but selected excerpt
three, which failed the pointer check. The gas-phase question still cited an
unlabelled page. The Slater subscript question never received its target page.

The model comparison cleared the predeclared threshold of two additional
book joint passes without regression on the other set. Numbering lost a
secondary answer on Qwen3. No default model or ranking changed.

### Should the model copy a quote or select an excerpt?

A third run alternated both instructions on Qwen4 with the same evidence.
All numbered joint and checked grades repeated. Exact output lengths varied.

| Qwen4 reference | Books joint /14 | Books checked /14 | Other joint /8 | Other checked /8 |
|---|---:|---:|---:|---:|
| Copied quote | 11 | 8 | 7 | 5 |
| Numbered excerpt | 12 | 11 | 7 | 7 |

Numbering gained three checked book answers and two others with no losses.
The two pointer tests differ. Copying requires three whitespace-delimited
tokens, an exact match after collapsing whitespace, a unique passage and a
single page across all of its sources. Numbering permits a multi-page
passage when one primary region is on the cited page. Two brief quotes,
the temperature unit and a coordinate pair, uniquely matched the correct
passages but fell below the length threshold. Counting those would narrow
the advantage to two book cases and one other. Prefer numbered references
for this workload. When the user needs verbatim wording, retrieve it from
the selected passage and check it against the PDF.

### Why page hits were misleading

The first run compared three selectors with Qwen3. A primary hit requires
at least one labelled primary block and its page in the supplied excerpts.
A question may need more than one. The new selector sums inverse document
frequency for distinct matching words and adjacent word pairs.

| Selector | Book page /13 | Book primary /13 | Other page /8 | Book joint with page /14 | Book joint with quote /14 |
|---|---:|---:|---:|---:|---:|
| Lexical top three | 11 | 10 | 7 | 5 | 5 |
| Weighted words and pairs | 9 | 9 | 5 | 5 | 5 |
| Two lexical plus one visual | 13 | 12 | — | 6 | 7 |

The word-pair selector fell short of the required two additional primary
hits and lost two of the eight secondary page hits. The mixed selection
missed both labelled gas-phase blocks even though a returned passage listed
a relevant page. Requesting a verbatim quote with mixed selection gained
one joint pass, below the required two. Only three of those seven joint
passes had a unique, matching quote of three or more whitespace-delimited
tokens on an unambiguous page with a labelled primary block.

Across the first run's book quote conditions there were 23 distinct passage and quote
pairs with an unambiguous passage match. The CLI confirmed six directly in
regional PDF text and three more after ignoring spaces. Fourteen remained at
block level. The original PDF or crop is essential for those checks.

### Method and limits

Baseline `6fd0e17`. Both runs used the same saved v1 [book conversions and
visual rankings](book-and-ocr-probes.md). The other PDFs were selected by
matching available bundle source hashes to [general](../tests/agent_questions.json)
and [equation and figure](../tests/equation_figure_agent_questions.json)
questions. The attention denominator question gives the answer in its
instructions and was excluded before testing. Historical conversion hashes
differ from the original benchmark pins. These are development observations
on a small, related set of questions.

All inference ran locally on the M2 Ultra with Ollama 0.40.25,
`qwen3:4b` and `qwen4:35b-a3b-nvfp4`. Both received only text, even on
figure tasks. The budget was 1,536 lexical evidence tokens, 8,192 context
tokens, 192 output tokens, thinking off, seed and temperature zero. Numbering
adds labels within the same cap. The order of model and prompt pairs varied
by question. One attempt per condition, no retries. All three truncations in
the first 116 calls counted as failures. The next runs completed all 88 and
44 calls, respectively.
On the mixed book set Qwen4 used 9,500 reported prompt tokens and 579 output
tokens with numbering, versus 8,800 and 493 with page alone. Different
tokenizers, cache states and model loads prevent a speed or cost inference.

The scorer now preserves Greek letters, ignores empty phrase candidates,
requires complete words and recognizes the Unicode minus. Previously μ
became an empty phrase that matched arbitrary answers. Rescoring the earlier
56 replies changed no grades. The strict labels can still reject valid
paraphrases or credit only part of a multi-part answer. Numeric scoring
checks magnitudes and signs within label tolerances and does not grade units.

### Reproduction

Use an isolated scratch root containing `books/*/v1/passages.jsonl` for the two
books and `secondary/*/v1/passages.jsonl` for the seven other documents.
Place the full page rankings from `probe_visual_pages.py` in `visual.json`
for Relativistic Quantum Chemistry and `atkins.json` for Atkins. Match the
input hashes in the results file. The two local model IDs are recorded there.
Use fresh filenames because the probes refuse to overwrite replies.

```bash
.venv/bin/python scripts/probe_answer_support.py "$root" "$root/support-01.jsonl"
.venv/bin/python scripts/probe_answer_support.py "$root" "$root/support-02.jsonl" --numbered
.venv/bin/python scripts/probe_answer_support.py "$root" "$root/support-03.jsonl" --citations
```

Keep raw replies and timings private. Group rows by cohort, mode, model and
style. Count failures in the denominator and exclude only the deliberate
refusal from retrieval denominators. The last two runs use mixed retrieval for
books and lexical top three elsewhere. Their published per-question outcomes
record the strongest check passed. A miss means the answer failed grading.
