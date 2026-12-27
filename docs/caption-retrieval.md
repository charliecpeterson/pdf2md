# Detached captions and paired retrieval

**The converter now puts an unambiguous detached caption under its figure.**
This fixed the wave-model example from the [previous study](reference-validation.md).
The experimental ranking rule gained five complete pairs in 32 searches, all
on figures. It also lost one previously retrieved discussion. `pdf2md find`
keeps its existing literal search.

## Which captions moved

On the six earlier papers, we found six detached numbered captions. The
[geometry check](../src/pdf2md/visual.py) attached five. We inspected all
six against the printed pages. In [the remaining case, page 18](https://arxiv.org/pdf/2502.08095#page=18),
the parser had assigned the preceding Figure 10 caption to the Figure 11
image. Figure 11's own caption remains separate. The rule leaves existing
associations intact, including this error.

The five recovered captions sat 8.8 to 18.4 points below the image. We set
the limit at 20 points and required horizontal centers to agree within 10%
of the narrower width. A competing panel, duplicate label, competing caption,
intervening block center or failed crop prevents assignment. Only a single
caption region labelled Fig. or Figure with a number followed by a period
or colon qualifies. The original block and its source box remain available.

We replayed the saved parser states of the six earlier and six new papers
through the converter. All 2,326 blocks across 197 pages retained their IDs
in order, with zero drops and identical coverage flags. Each new caption
appeared once in Markdown, with its box in the figure passage and a working
crop. With the same two target IDs, the experimental ranker retrieved both
passages for the earlier `layers` example on **0/2 queries before and 2/2
after**. This was a development example.

All 34 figure captions in the new papers already had owners. All six
passage files stayed byte-identical. For a separate diagnostic we hid all
34 associations in both directions, leaving text, layout and crops intact.
We required at least half restored and no wrong assignments. The rule
restored 25, all matching the original owner and the printed page on visual
inspection. All nine declines came from two papers with gaps of 21.1 to
26.6 points. We kept the original cutoff. This test cannot estimate
accuracy on new naturally detached captions.

## Retrieval on the six new papers

Before inspecting converted passages, we fixed [16 targets](../tests/caption_retrieval_questions.json)
from the PDFs, including the page and a discussion cue. We mapped them to
[primary passage IDs](../tests/caption_retrieval_targets.json) before scoring.
Each of ten figures and six equations had a numbered query and a topic-only
query. The two queries share a target. All 32 stayed in the denominator.
We scored the original, unmasked passages within each paper. All methods
returned three results within 1,536 lexical tokens. A complete pair required
both exact IDs, so an alternative valid explanation can score as a miss.

| Method | Object | Discussion | Both | Both by number | Both by topic |
|---|---:|---:|---:|---:|---:|
| Lexical benchmark | 25/32 | 26/32 | 19/32 | 10/16 | 9/16 |
| Preserve | 29/32 | 27/32 | 25/32 | 13/16 | 12/16 |
| Protect all baseline paragraphs | 25/32 | 28/32 | 21/32 | 11/16 | 10/16 |
| Reserve a result for the object | 28/32 | 27/32 | 24/32 | 12/16 | 12/16 |

[Preserve](linked-evidence.md) combines the object, strongest lexical
paragraph and best linked paragraph, filling spare slots in lexical order.
The new rule uses this even when all three baseline hits are paragraphs.
For an unresolved or conflicting explicit number it keeps lexical order.
All 16 synthetic unknown numbers and both absent figure requests in the
caption-only paper kept that order. A lexical hit may still contain a figure.

The decision required four more complete pairs than lexical, at least as
many as Preserve, no individual lexical pair or discussion losses and no
forced promotion on unresolved numbers. The new rule kept all 19 lexical
pairs and gained five across three papers, but fell one short of Preserve.
On the Mott relation the named query had no resolvable equation label.
Preserve found the pair by fallback. The topic query displaced the correct
second-ranked explanation while promoting a different equation.

The [breakdown](results/caption-retrieval-2026-12-26.json) shows where to
look next. Figure pairs rose from 13 to 18 of 20. Equation pairs stayed
at 6 of 12. All five unresolved numbered requests were for equations
with integer labels. Two transcriptions already ended in spaced parenthesized
numbers such as `( 1 )`. Test reading those labels against independent page
geometry before using them for navigation. Check for ordinary parenthesized
terms and duplicate tags on separate papers.

## Reproduction

Use PDFs named by arXiv ID under `$root/papers`. The 66 pages came from
[bilayer transport](https://arxiv.org/pdf/1103.4270),
[plasmons](https://arxiv.org/pdf/1404.2763),
[laser processing](https://arxiv.org/pdf/1812.09839),
[liquid time crystals](https://arxiv.org/pdf/2202.05407),
[jumping droplets](https://arxiv.org/pdf/2212.07334) and
[impact on an oscillating substrate](https://arxiv.org/pdf/2306.10688).
The jumping-droplet PDF includes figure captions without the corresponding
figures. Its equation target remains in the main comparison.

```bash
# Baseline fb19634, Docling 2.108.0 on RTX 4090
.venv/bin/pdf2md convert "$root/papers" -o "$root/cuda/out" --no-digitize --no-figure-ocr
# Current checkout, unused output path
.venv/bin/python scripts/probe_caption_retrieval.py "$root" "$root/results.json"
```

The probe checks passage hashes, document IDs, reference links and target
pages. A changed snapshot needs new target mappings. Sum `both` in `cases`
for each method across `named` and `topic`. Compare each hit against
`lexical`. The `lexical` field inside a method is its token count.
In `controls`, check for `unresolved` and unchanged IDs. In `audit`,
compare each masked assignment with its expected owner.

For the separate converter check, replay each original PDF using
`convert_file` with `engine=StoredEngine(version_dir, ())`,
`Config(digitize_figures=False, ocr_figures=False)` and a fresh output
root. Use the [previous six snapshots](reference-validation.md) for the
development set. Find recovered blocks by `extra.figure_caption_method`
and compare `extra.figure_caption_of` with the figure block ID. The
[results](results/caption-retrieval-2026-12-26.json) include the expected
block IDs and pages.
