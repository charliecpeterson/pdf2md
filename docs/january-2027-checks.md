# January 2027 checks: Marker 2.2, Docling 2.159, PaddleOCR-VL on tables

Three tools had new releases. Each was run on the same inputs as the version or reader it
would replace. All GPU runs used one RTX 4090.

## Marker 2.2.1

olmOCR-bench, 1,403 PDFs, scored with olmocr 0.4.27. The scorer reproduced the earlier
Marker 2.0 scores exactly before it was used on the new ones. This is Marker alone, not
Marker through pdf2md's adapter.

| Subset | 2.0 | 2.2.1 `balanced` | 2.2.1 `vllm` |
|---|---|---|---|
| Overall | 74.7 | 78.8 ± 1.0 | **80.4 ± 1.1** |
| arxiv_math | 81.3 | 83.7 | 86.6 |
| headers_footers | 95.5 | 93.6 | 94.1 |
| long_tiny_text | 63.6 | 76.7 | 79.0 |
| multi_column | 74.9 | 78.8 | 81.9 |
| old_scans | 42.2 | 43.7 | 43.5 |
| old_scans_math | 70.3 | 76.4 | 76.2 |
| table_tests | 70.2 | 77.7 | 82.6 |
| baseline | 99.9 | 99.9 | 99.6 |

Datalab reports 83.7 for `vllm`; this run did not reach it. `vllm` took 0.6 to 1.8 s per PDF.
Old scans did not improve, and header and footer removal got slightly worse. Decision: offer
the mode as `--marker-mode`, and keep Docling as the default, which needs no server.

Through pdf2md's adapter the modes were compared on 424 hand-labelled table cells from seven
papers. `fast` gave 389 as printed and 2 wrong values, `vllm` gave 392 and none wrong, and both
versions of Docling gave 413 and none wrong. `vllm` lost 6 cells with rows it did not find, and
the other 26 kept the value but not its printed form.

## Docling 2.108 to 2.159

29 documents, 504 pages, formulas off, both versions on the same machine.

| | 2.108 | 2.159.2 |
|---|---|---|
| Pages with low word recall | 37 | 12 |
| Pages with an ordering problem | 31 | 14 |
| Pages with split lines | 11 | 0 |
| Numbers kept, of 42,175 | 35,424 | 37,162 |
| Table cells equal to the page | 7,867 | 9,315 |
| Table cells that differ | 1,265 | 478 |
| Tables flagged | 33 | 38 |
| Blocks with accent damage | 11 | 13 |
| Time | 510 s | 609 s |

One paper reads slightly worse: two pages of low recall and one ordering fault it did not
have. Four things had to change with the upgrade.

- The new parser decodes the MathematicalPi fonts that PDFium cannot, so our own text-layer
  checks now decode them too (`pi_fonts.py`).
- It emits some plot labels as loose text, which the adapter folds back into the figure.
- It reads formulas with the model's token cache off, by accident: it asks for the cache in
  a generation config, and transformers 4 takes the model's own setting over it. One paper of 33
  equations went from 30 s to 157 s. The table above has formulas off and did not show it.
  The adapter turns the cache back on, and the same formulas read in 23 s.
- It discards the rows and columns of a table that its structure model could not finish, which
  happens near 1,000 cells, and returns the text in one cell. The old version returned the
  cut-off grid as if it were whole. The adapter now shows the image, keeps the text as
  printed lines, and raises the table for review.

Equations were compared on six papers, by how many the text layer could not confirm and
so stay backed by their image: 60 of 129 with 2.108, 58 of 131 with 2.159.2, and 56 of 131
with the model at float32, which is what the adapter now asks for on a CPU.

The whole quality corpus, 37 documents and 3,522 pages with formulas on, against the stored
baseline. Parts of that baseline came from older releases of pdf2md, so not all of the
difference is Docling's.

| | Baseline | 2.159.2 |
|---|---|---|
| Pages with low word recall | 328 | 138 |
| Pages with split lines | 414 | 0 |
| Pages with an ordering problem | 230 | 222 |
| Equations that need their image | 6,394 of 6,550 | 4,625 of 6,576 |
| Tables | 909 | 1,008 |
| Tables flagged | 315 | 457 |
| Broken ligatures | 26 | 8 |
| Blocks dropped | 0 | 0 |

One thing got worse. In the longest textbook the same check finds printed rows merged in 38
tables against 14 before, mostly in the contents pages and the data section. Each is flagged
with its image beside it. Cells that differ from the page rose there from 589 to 955, but 266
of those are on three index pages now read as tables, where the words are right and the cell
boxes cut off their last characters; in the chapters the count fell by 5.

Three other rises are not losses. Of the 142 more flagged tables, 81 are in one
supporting-information file whose fixed-width listings used to be plain text. The same
textbook went from 54 pages with an ordering finding to 105 after 111 of its pages lost their
split lines and could be checked at all; the check assumes columns as tall as the page, and
its sections restart theirs. Another book went from 44 low-recall pages to 86 because the text
layer stores a hat on the other side of its letter; the words are there.

## PaddleOCR-VL 1.8 as a second reader

26 tables that MinerU read from three scanned documents, 4,032 numeric cells.

| | PaddleOCR-VL 1.8 | Tesseract |
|---|---|---|
| Cells it read differently | 83 | 769 |
| Cells it could not place | 71 | 1,355 |
| Known MinerU digit errors found, of 7 | 7 | 2 |

The 77 disagreements in the six densest tables were checked against enlarged crops of the
page: PaddleOCR-VL was right in 69, MinerU in 3, and 5 were too worn to call. The crops hid
which reader gave which value, but the checker, an AI model, had seen the list of values before, so
this was not fully blind. MinerU therefore misread at least 2.2% of those 3,080 cells and about
8% of the worst table.
Decision: ship it as `--table-reader-url`, naming each differing cell and changing none.
Three wrong in 77 is too many to let it overwrite a value.
