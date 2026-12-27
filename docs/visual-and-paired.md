# Checking images and two-part answers

Search separately for each claim. Keep the passage ID, source role and physical
PDF page with each answer. Open a crop when the claim depends on a symbol, tick
or panel, and check that the crop actually shows it. An adjacent image can make
a correct answer worse.

The [follow-up retrieval study](linked-evidence.md) tests selecting a visual
and its discussion together on six fresh papers.

These are development results from 26 December 2026. The [results file](results/visual-and-paired-2026-12-26.json)
lists misses, input hashes, token totals and the decision rules set before
inference. Conversion and search defaults are unchanged.

## Does the image help?

| Supplied evidence | Text | Text and box | Text and full-width strip |
|---|---:|---:|---:|
| Known equation, 12 questions | 8 | 10 | 9 |
| Known figure, 9 questions | 3 | 8 | untested |
| Retrieved passages, 10 questions | 8 | 7 | untested |

Each pass requires an accepted answer, physical page and numbered excerpt
whose primary source is on that page. Where the question names a block, the
excerpt must also match a labelled primary block. All 21 [component questions](../tests/visual_component_questions.json)
and three retrieval questions have block labels. The other seven have a
weaker page and excerpt check. None of these checks proves how the model
obtained its answer.

**Known regions.** We supplied the first passage split of the labelled block.
All nine figures came from one chemistry textbook. The equations cover four
sources, including a scan. The questions target specific visual details and
the text arm can include OCR or extracted chart data. Adding the corresponding
box gained eight answers and lost one. On the lost case the model returned
8.3498 for an integer group number it had read correctly as 8 from text.

The full-width strip kept the vertical limits of each equation. On Slater
page 22 it restored the clipped left side, but the model still declined to
identify the subscript. On page 29 the box showed only the equation number.
All three answers gave the correct sign, so the box score alone would hide
the defect. Widening also changed a correct letter O to digit zero on GRASP
page 35. Neither clipped case improved. Inspect the page when a crop is partial.

**Retrieved passages.** We reused ten visual questions from the
[earlier comparison](answer-support.md) and held the ordered excerpts fixed
between arms. We attached the first retrieved equation or figure with primary
bounds and a crop or figure asset. Seven images were on a labelled page, two
were elsewhere and one question had no eligible image. That last question
remained in both arms with text alone. On the Clapeyron question the correct
passage was on page 158, but the first eligible image was a figure on page
161. The answer changed from correct to a refusal. Reported prompt tokens
rose from 8,796 to 12,606 across the ten questions.

The known-region gain cleared the two-answer threshold. The retrieval loss
failed the second requirement for automatic image use. The sets differ in
content and difficulty. Compare conditions within each row.

## Can both claims be checked?

The [eight pairs](../tests/paired_evidence_questions.json) span six documents.
Seven require different pages. One requires two equations on the same page.
The questions are already separated into parts. This tests evidence selection
and attribution, leaving automatic question decomposition untested.

| Selection | Both labelled blocks retrieved | Checked parts | Both checked |
|---|---:|---:|---:|
| One combined query | 1/8 | 5/16 | 1/8 |
| One query per part | 3/8 | 9/16 | 3/8 |
| Supply both labelled passages in question order | 8/8 | 16/16 | 8/8 |
| Supply them in reverse order | 8/8 | 15/16 | 7/8 |

The first two rows use the same lexical ranker and at most two passages.
The combined query takes the top two. For separate searches, each part takes
its highest ranked distinct hit from the top two. Neither uses the answer or
page labels. Separate searches gained kinetic balance, phase boundary and
pseudopotentials, and lost chemical potential. This met the planned threshold
of two more pairs retrieved with no net loss of checked pairs. The last two
rows measure reading when selection has already succeeded.

**Withholding one passage.** We ran each pair twice more, once with each
passage alone. The model had to cite the supported answer and return
`insufficient evidence` with both pointers zero for the missing one. It
abstained correctly 15/16 times and passed both requirements 14/16 times.
It supplied the correct positional encoding base, 10000, while citing a
learning-rate formula that contains no such value. That failed the requirement
for 16 clean refusals. Check each citation even when the answer looks familiar.

**Sensitivity to incomplete labels.** We inspected all correct answers rejected
by the citation check. Two additional split pairs have direct support in prose
on the requested page. The attention paper names both softmax and ReLU, and
the GRASP manual states the transition rank. Accepting those alternatives
after review would give 5/8 split and 1/8 combined. The combined search's
attention excerpt discusses scaling but omits softmax. The table retains the
original block labels.

The reversed-order miss and one failure with a passage withheld both cite
page 7 for the carbon comparison in the pseudopotentials paper. The figure's
primary page is 8. Its referring paragraph on page 7 supports the answer.
For this kind of claim, follow the context source to the paragraph and cite
it directly. Future evaluation should label all supporting passages before
testing on new documents.

## Reproduction

Use the [saved inputs](answer-support.md#reproduction) with their exact
passage and page-ranking hashes. Place each matching `source.pdf` beside the
`v1` directory. Books can also use `study/<document>/source.pdf`. The probes
check PDF hashes against the passage document IDs. The image probe recomputes
the earlier mixed book and top-three paper selections from the pinned inputs.
It needs no prior model replies. Use fresh output paths in private scratch.

```bash
.venv/bin/python scripts/probe_source_images.py "$root" "$root/visual-01"
.venv/bin/python scripts/probe_paired_evidence.py "$root" "$root/paired-01.jsonl"
```

Both probes used local Ollama 0.40.25 on an M2 Ultra with
`qwen4:35b-a3b-nvfp4` (3586b16b4539). The [chat API](https://docs.ollama.com/api/chat)
received structured output requests with thinking off, temperature and seed
zero, 8,192 context tokens and 192 output tokens. Numbered text was capped at
1,536 lexical tokens. The [vision request](https://docs.ollama.com/capabilities/vision)
adds a base64 PNG and its excerpt number outside the text budget. Images use
220 dpi and six points of padding, rendered from the verified PDF.

Condition order rotated by question. All 74 visual and 48 paired calls
completed once without retries. Count failures in the denominator. A replay
of saved replies matched all selections, rendered image hashes and grades.
This checks the harness, without measuring generation variance. Raw replies
and crops stay private. These small, partly overlapping development sets
cannot establish general accuracy or speed.
