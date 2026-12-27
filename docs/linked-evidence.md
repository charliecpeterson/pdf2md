# Finding a visual and its discussion

**Follow an explicit reference and keep a separate prose result.** When
checking a paper, open the numbered object and the paragraph that explains
it. An immediately adjacent passage often belongs to another result. If the
number cannot be resolved, check the page before citing a substitute.

## Results, 26 December 2026

Each column counts successes in 24 searches. The main run uses CUDA with
equation transcription. The last column repeats the paired check on a Mac
with equations retained as crops.

| Strategy | CUDA object | CUDA discussion | CUDA both | Mac both |
|---|---:|---:|---:|---:|
| Lexical | 10 | 21 | 8 | 8 |
| Type | 11 | 19 | 9 | 8 |
| Number | 15 | 19 | 12 | 12 |
| Linked | 19 | 19 | 18 | 19 |
| Adjacent, exploratory | 16 | 7 | 7 | 7 |
| Preserve, exploratory | 19 | 21 | 18 | 19 |

The [measurements and decision rules](results/linked-evidence-2026-12-26.json)
show ten gains and zero losses in complete CUDA pairs versus lexical ranking.
Linked improved five papers and tied on the sixth, gaining zero to three of
four queries per paper. For named queries complete pairs rose from 5/12 to
10/12. For topic-only queries they rose from 3/12 to 8/12. Figures improved
from 8/14 to 13/14 and equations from 0/10 to 5/10. These are retrieval
counts. No language model was asked to answer the questions.

We required at least four more complete pairs than lexical, two more than
Type and Number each, no net loss in either query style and no net loss of
discussion hits. **Linked failed the discussion requirement** on CUDA. It
lost the discussion in both chute-flow queries and in the named radial
profile query, gaining one in the rotating drum paper. On the chute-flow
paper the transcription contains a spaced parenthesized 2 followed by
unrelated text. No unambiguous equation 2 tag was available. Following the
paragraph link sent the reader to equation 6.

Keeping the strongest paragraph recovered both chute-flow discussions.
It retained all 18 complete pairs while using 19,127 lexical tokens across
the CUDA queries, compared with 22,013 for lexical ranking. The original
profile discussion was still displaced. The PDF's glyphs in the equation
region end with `(2.4)`. The [number extractor](../src/pdf2md/enrich.py)
accepts integer labels with an optional letter and skipped this one in both
runs. The next test should cover section numbers and conflicting references
on new papers, with a check for individual lost discussions. The current
results leave search defaults unchanged.

## What counts as a hit

The [previous experiment](visual-and-paired.md) found that the first available
image could distract a reader answering a different question. Here the task
is narrower. Given a single paper, find **both** the printed object and a
specific passage discussing it, in three results. A mention of an equation
doesn't count as retrieving the equation. Referring text copied into a figure's
context doesn't count as retrieving the paragraph in its own right.

The [questions](../tests/linked_evidence_questions.json) name seven figures
and five equations. Each target gets two queries. For example, the first asks
for figure 1 and the discussion of the rotating drum apparatus and tube
dimensions. The second omits the number but keeps the word “figure”. The
rankers see only the resulting query and that paper's bundle. No page, answer,
discussion cue or expected passage ID enters selection.

These papers were fresh to this project benchmark. We checked arXiv identifiers
and PDF hashes against tracked benchmark material and checked hashes against
local scratch provenance. The six sources are [rotating drums](https://arxiv.org/pdf/2407.21464),
[granular chute flow](https://arxiv.org/pdf/2501.10631),
[optical charging](https://arxiv.org/pdf/2507.17591),
[droplet spreading](https://arxiv.org/pdf/2508.01053),
[Brownian motion](https://arxiv.org/pdf/2508.05031) and
[oscillating droplets](https://arxiv.org/pdf/2510.27538). They are all
born-digital physics papers. Treat these 24 queries as 12 related targets
in six papers. They share topics and two pairs share a discussion paragraph.

We selected the targets, source pages and discussion cues with Poppler from the
PDFs before inspecting the converted passages. Then we mapped them to exact
passage IDs using caption numbers, printed equation positions and discussion
text. A multi-page paragraph qualifies on any of its primary pages. We retained
all targets and froze the IDs before ranking each set. This tests retrieval
of particular evidence, so another valid discussion may score as a miss.

## Retrieval rules

All strategies return up to three distinct passages under the same 1,536
lexical-token ceiling including excerpt labels. With no additional priorities
the result order is the existing [agent benchmark](../scripts/agent_benchmark.py)
lexical ranking. This differs from the literal substring search in `pdf2md find`.

1. **Lexical** ranks by query word coverage, then frequency and brevity.
2. **Type** gives the best lexical hit of the requested kind first place.
3. **Number** prefers a unique printed number within the requested kind,
   falling back to type. The index reads figure captions and equation numbers
   or LaTeX tags from `provenance.json`.
4. **Linked** also uses explicit mentions in paragraphs and the passage
   `context` source records in both directions. Without a resolved number it
   can follow a higher-ranking paragraph to a single linked object of the
   requested kind. It then prioritizes the best matching linked paragraph.
   Remaining slots use lexical hits.

We added **Adjacent** after seeing the Mac results. It takes the Number
arm's selected object and the immediately preceding and following passages
in bundle order, filling any remaining slots lexically. Its results are
exploratory. Replaying the four original arms on the Mac inputs preserved all
96 selections and scores. **Preserve** was added after both runs. It gives
priority to the linked object, the highest-ranked lexical paragraph and the
best linked paragraph, then fills any unused slots lexically. The follow-up
required 21 discussion hits in each run and no losses of complete pairs
against Linked. It met that rule on the same data used to design it. Both
exploratory comparisons need independent replication.

## Reproduction

Use the six PDFs named by arXiv ID with the SHA-256 values in the questions.
The conversion used revision `ec831de`, Docling 2.108.0 and its cached models.
The main batch ran on an RTX 4090. A partial MPS attempt with formula
recognition stopped during the second paper and contributed no scores.
The separate M2 Ultra run disabled formula transcription. Compare retrieval
methods within each run. The device and parser configuration changed together.

```bash
# CUDA
.venv/bin/pdf2md convert "$root/papers" -o "$root/cuda/out" --no-digitize --no-figure-ocr
# MPS
.venv/bin/pdf2md convert "$root/papers" -o "$root/crops/out" --no-digitize --no-figure-ocr --no-formula
# Score the saved bundles with the current probe in a fresh output location.
.venv/bin/python scripts/probe_linked_evidence.py "$root/cuda/out" "$root/main.json"
.venv/bin/python scripts/probe_linked_evidence.py "$root/crops/out" "$root/crops.json" \
  --targets tests/linked_evidence_crops.json
```

The [probe](../scripts/probe_linked_evidence.py) checks the passage bytes,
resolved reference links, primary pages and content types against the
[CUDA](../tests/linked_evidence_targets.json) or [MPS](../tests/linked_evidence_crops.json)
snapshot. A new conversion may change the block IDs or the passage bytes.
Reconcile the source locations and freeze separate targets before scoring a
new snapshot. Use fresh filenames. Group by query style and strategy and
count `both` once per query. The `lexical` metric counts evidence tokens.
No inference or PDF access is needed for scoring.
