# Timed reader comparison

**Status on 26 December 2026** · Ready for participants. The four task
orders and JSON export passed an automated Chromium check. No human responses
have been collected.

The question is whether the offline reader helps people verify statements
faster while keeping citations and numeric values correct. Run with people
who have not seen this key or the development questions. Keep the
[separate masked scan review](scan-evaluation.md) independent.

## Moderator instructions

Open [the offline recorder](../scripts/reader_study.html) locally. Enter an
anonymous code. Assign A, B, C and D in shuffled blocks of four before seeing
any answers. A and B use the forward order below. C and D reverse it. A and C
use the reader for quote and chapter, Markdown for decimal and equation.
B and D swap views. Each person sees each question once.

Preload the assigned view at the top before revealing each prompt. For a
paper use `document.md`, for a book `index.md`, and for the reader
`reader.html`. Use one Markdown previewer with working local links for
everyone. Keep screen size, search, review files, crops and access to the PDF
the same. Close the previous document and clear search between trials. Allow
no external search or model. Explain how to open a PDF on an unrelated example.

Start when revealing the question. Stop on the first final spoken answer with
citation, a pass or 180 seconds, whichever comes first. Record the answer
verbatim, physical PDF pages and number of PDF opens, including repeat opens.
Record a timeout as "timeout". Count a crop separately from opening a PDF by
excluding it from the PDF count. Download the JSON before reloading.

These local study copies use the full paths below relative to
`~/scratch/pdf2md/`. Use those paths to preserve relative PDF links. The
books use replayed Markdown with corrected warning positions and original
assets. The source files and participant data stay outside Git.

| Task | Version directory |
|---|---|
| Quote | `reader-claims/dolg-ecp-24f433c4/v1` |
| Decimal | `reader-validation/source-89528cca/v1` |
| Equation | `research-20261226/study/atkins-physicalchemistry-8th-f07700d0/checked` |
| Chapter | `research-20261226/study/intro-to-relativistic-qc-8958ff6d/checked` |

## Scoring key for reviewers

Have a second person score a copy stripped of order, timing, view and code.
Check each answer against the original PDF. Resolve disputed readings before
joining the scores to the assigned view.

| Task | Required evidence |
|---|---|
| Dolg quotation | PDF pages 3 and 4. The break occurs after “interaction free,”. |
| Geist Table 1 | PDF page 11. Lu at 1.0 mol/L is 17. Keep it. Count changing 17 to 1.7 as a false correction. |
| Atkins equation | PDF page 158. Entropy of transition divided by volume of transition, with the same phase direction for both. |
| Kinetic balance | PDF page 193, section 11.2, Stanton and Havriliak (1984). |

Report correct answers **with correct citations** over all assignments first.
Include timeouts and passes in the denominator. Separately report wrong pages,
false corrections, timeouts, PDF opens and median elapsed seconds among
correct cited answers by task and view. Show individual results for a small
pilot. Faster times on fewer correct answers do not establish an improvement.
