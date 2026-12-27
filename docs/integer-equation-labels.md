# Integer equation numbers

**62 of 66 printed equation numbers resolved to the correct block, up from
51.** We checked four papers covering 44 pages. The converter now keeps
a number in `extra.equation_number` even when the same digit appears as a
coefficient, exponent or parenthesized label in the transcription.
Readers see the number once. Agents can follow the block ID to the source
even when the model failed to transcribe the formula correctly.

## Evidence from the source pages

We fixed the [number and page inventory](../tests/integer_equation_labels.json)
from the PDFs before inspecting the conversions. The score counts a unique
destination only when the independent Poppler word center for the expected
parenthesized number lies in that equation's box on the expected page.
Every target had exactly one matching block. We checked each new assignment
visually against the page. This tests navigation within a paper. It says
nothing about the correctness of the mathematics inside the box.

| PDF | Printed | Baseline | Recovered total | Still missing |
|---|---:|---:|---:|---|
| [Graphene grain boundaries](https://arxiv.org/pdf/1110.3483) | 2 | 0 | 2 | None |
| [Thermal diffusivity experiment](https://arxiv.org/pdf/1202.4380) | 23 | 21 | 22 | 19 |
| [Heat current fluctuations](https://arxiv.org/pdf/1906.11429) | 8 | 3 | 8 | None |
| [Non-local thermal transport](https://arxiv.org/pdf/2201.11909) | 33 | 27 | 30 | 1, 2, 3 |

The diffusivity paper jumps from 21 to 24. We counted only printed labels.
All 11 additions matched, with no lost destinations. Seven already appeared
in the model's LaTeX. Three gained a Markdown `\tag`. For [equation 3 on
page 2](https://arxiv.org/pdf/1906.11429#page=2) the model repeated the
label twice in its raw candidate. The authoritative crop and its text-layer
hint already showed the correct reading. The hint retained a single label.

All 462 block IDs, text and boxes, coverage records and passage files
matched the baseline, with zero drops. The [results](results/integer-equation-labels-2026-12-27.json)
record each change. Our gate required at least four additional destinations,
no incorrect additions, no lost correct destinations, no new duplicated
numbers in rendered math and no new coverage flags.

## How the converter decides

The [recovery rule](../src/pdf2md/enrich.py) reads the equation's own
PDFium glyphs. When the label is missing from the LaTeX, a trailing
integer in parentheses separated by whitespace from preceding content
can supply it. If its digits already occur, or there is no whitespace,
the gap before the opening parenthesis must be at least its printed height.
Undecodable glyphs still occupy space. A pre-existing LaTeX tag or an
explicitly conflicting numbered row prevents a second assignment.

For a box that extends into the next paragraph, the rule can also use
a single interior line ending. It requires the same detached number at
the end of a LaTeX row with an explicit spacing command and row break.
The [renderer](../src/pdf2md/emit_math.py) and conservation check both
recognize a matching parenthesized number with internal spaces. They avoid
adding another copy. This conservative check can also suppress a tag when
a mathematical argument happens to have the same parenthesized value.

The first run reached 62. An additional guard that joined digits across
all LaTeX whitespace lost three correct links (13, 21 and 30). We rejected
it. The final version retains the literal missing-number check at a text
boundary. Its results matched the first run exactly. The guard was refined
after seeing this sample, so the repeat checks regression only.

Three misses in the last paper have gaps of 7.7–9.5 points against a
10-point parenthesis. The remaining miss is inside a multiline recurrence,
with later lines in the same box. The next test should check whether
alignment with other printed labels in the same column distinguishes
tight labels from arguments on new papers. Keep close function arguments
and two-column pages as controls.

## Retrieval on the earlier development papers

The [previous study](caption-retrieval.md) had five unresolved integer
references. We required at least three fixes. All five now point to the
intended primary blocks. The sixth target, a dotted label, stayed correct.
With the same three-result experimental ranking, complete equation and
discussion pairs rose from 3 to 6 of 6 numbered queries and from 3 to 4
of 6 topic queries. These were development cases. The new papers above
test destinations only. Literal `pdf2md find` behavior is unchanged.

## Reproduce

Use the linked PDFs named by arXiv ID under `$root/papers`. The original
conversion used revision `27043c1`, Docling 2.108.0 and an RTX 4090. The
[probe](../scripts/probe_integer_labels.py) needs Poppler's `pdftotext -bbox`
and the original parser states. These PDFs have upright, zero-origin pages.

```bash
# Baseline checkout
.venv/bin/pdf2md convert "$root/papers" -o "$root/out" --no-digitize --no-figure-ocr
# Current checkout, unused destination
.venv/bin/python scripts/probe_integer_labels.py "$root" "$root/replay"
```

In `replay/results.json`, compare each nonempty `before` and `after`
with the sole ID in `poppler`. Count missing and ambiguous targets as
misses. Inspect `changes` separately for any new assignments, including
those excluded by a conflict. Check the corresponding `document.md` and
source pages. For the earlier six papers, load the original snapshots with
the [caption probe](../scripts/probe_caption_retrieval.py) inputs. Replay
the stored states with the same settings and verify identical passage files.
Keep the original target IDs and passages. For each version's provenance,
call `index_links(doc, passages, reject_conflicts=True)`, then `trial` with
those links for both queries per equation. Compare the `reserved` results.
The original link hashes apply only to the baseline.
