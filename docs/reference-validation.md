# Section numbers and conflicting references

**The converter now recovers detached equation labels such as (2.4).**
On six fresh papers, 148 additional labels matched the printed numbers in
the source regions. The best experimental ranker found both an object and
its discussion in 18 of 32 searches. A stricter ranking rule protected
paragraphs but left too little room for figures. `pdf2md find` retains its
literal search behavior.

## What reaches the reader

The [equation check](../src/pdf2md/enrich.py) looks for a parenthesized
section and equation number, each one to three digits, with an optional
lowercase suffix. It requires a clear horizontal gap at least as wide as the
opening parenthesis is tall. This keeps a decimal argument like `f(2.4)`
from becoming a label. Undecodable glyphs still occupy space when calculating
the gap. A matching decimal already in the LaTeX or an existing tag prevents
insertion. The original integer recovery rule is unchanged.

The gap rule was developed on the earlier droplet paper, where it found 25
labels and fixed the named query for (2.4). The results below exclude that
paper. Poppler found the same parenthesized number as a separate word inside
each of the 148 newly labelled PDFium regions. This checks the printed
numbers and positions. It cannot establish the correctness of a transcription
or count all missing labels.

We rebuilt the six bundles from saved parser states. We expected 148 LaTeX
tags and found 145. Three image-backed equations instead display the number
in their text-layer hint directly under the authoritative crop. Each hint
and crop link appeared together once. All 1,609 blocks were accounted for
with zero drops. Coverage records matched and the passage files were
byte-identical. The labels are available to consumers of block provenance.
Searching passage text alone can still miss them.

## Retrieval on new papers

The [16 targets](../tests/reference_validation_questions.json) comprise
seven figures and nine equations, seven of them section-numbered. Each
target has a query with and without the number. A complete pair requires
both the intended object and the specific discussion as independent primary
passages in three results. The [previous study](linked-evidence.md) describes
the query template and 1,536 lexical-token budget.

| Ranking method | Object | Discussion | Both | Both with number | Both by topic |
|---|---:|---:|---:|---:|---:|
| Lexical benchmark | 12/32 | 22/32 | 10/32 | 6/16 | 4/16 |
| Preserve from the first study | 18/32 | 24/32 | 16/32 | 8/16 | 8/16 |
| Preserve with recovered labels and conflict checks | 21/32 | 25/32 | 18/32 | 10/16 | 8/16 |
| Protect all baseline paragraphs | 15/32 | 24/32 | 13/32 | 8/16 | 5/16 |

**Preserve replicated.** It keeps the strongest paragraph beside a linked
object and prefers the best linked paragraph for the remaining slot. It
needed four more complete pairs than lexical with no individual losses of
complete pairs or discussions. It gained six pairs without losing any of
either. All six gains were figure queries. The next row added two named
equation pairs. Relative to lexical, that row gained one or two pairs on
five papers and tied on the sixth. The [results file](results/reference-validation-2026-12-26.json)
records each change, the thresholds and input hashes.

**The stricter rule missed its target.** It needed at least four more
complete pairs than lexical and two more than Preserve while retaining
every lexical pair and discussion. It kept every such hit, but gained only
three pairs over lexical. All five losses against the recovered-label
variant occurred when three paragraphs filled all three slots. These were
the shock, Mie-mode and Janus figure targets.

The conflict checks exclude duplicated labels and objects with conflicting
printed and parser tags. The stricter rule keeps the baseline ranking when
an explicit number cannot be resolved. All 16 synthetic unknown-number
controls kept the baseline. This prevents forced promotion of an unrelated
object. Other images can still occur among the lexical hits. Five real named
queries were unresolved. In one, the caption and figure were separate blocks.
In another, the model had included a spaced parenthesized number inside its
LaTeX, so adding a second one would duplicate it. Conflicting tag behavior
was also tested with synthetic fixtures.

The next comparison should reserve a slot for a uniquely resolved visual
and retain the strongest paragraph when the other two results compete.
Test that combination with separate captions and unknown references before
adding a search option. These results measure retrieval within individual
papers. They give no estimate of downstream answer accuracy.

## Inputs and reproduction

We used 131 pages across [breaking waves](https://arxiv.org/pdf/2211.03238),
[wind waves and currents](https://arxiv.org/pdf/2305.11983),
[flow stability](https://arxiv.org/pdf/2310.20304),
[expanding spacetimes](https://arxiv.org/pdf/2502.08095),
[optical hopping](https://arxiv.org/pdf/2507.10058) and
[Janus particles](https://arxiv.org/pdf/2509.21088). None matched the
earlier tracked benchmark IDs or source hashes or the local scratch
provenance checked before conversion. These papers were selected for printed
numbering, with two integer-label controls. The paired queries share a
target and the six papers are a small sample.

We selected the objects, physical pages, discussion cues and query topics
from PDF text before inspecting converted passages. We then mapped them to
[fixed passage IDs](../tests/reference_validation_targets.json) using source
coordinates, captions and discussion text before scoring. All 16 remained
in the denominator. Exact targets can penalize another valid passage.

Use PDFs named by arXiv ID under `$root/papers`. The baseline conversion
used revision `45afece`, Docling 2.108.0 and an RTX 4090. Score the original
bundles with the current probe on a machine with Poppler's `pdftotext`.
It verifies the source and snapshot hashes, then recovers section labels
in memory for the two new ranking conditions only.

```bash
# Baseline checkout
.venv/bin/pdf2md convert "$root/papers" -o "$root/cuda/out" --no-digitize --no-figure-ocr
# Current checkout, fresh output path
.venv/bin/python scripts/probe_reference_validation.py "$root" "$root/results.json"
```

A changed parser snapshot needs fresh mappings before scoring. Sum the
`both` flags in `cases` over `named` and `topic`, checking each individual
discussion and pair against `lexical`. The `audit` records contain the
additional numbers and the list of Poppler candidates inside each box.
The probe expects upright, zero-origin source pages, as used here.
