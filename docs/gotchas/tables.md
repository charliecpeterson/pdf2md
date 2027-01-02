# Gotchas: Tables

The largest surface here, and the one the field reports care about most.

- **A spanning table that `enrich` rebuilt has HTML and no GFM, and everything that
  read rows from GFM saw an empty table.** GFM cannot express a span, so
  `_rebuilt_table` leaves it empty on purpose, and `table_artifacts` then wrote
  `"rows": []` and no CSV for a table whose cells sat correct in the HTML beside it:
  748 of 4,379 tables over 176 converted documents. `tables.table_rows` reads the HTML
  with each spanning cell's text at every position it covers -- what Docling's own
  Markdown export does with a spanning table `enrich` did not rebuild, so the two read
  alike -- and `expanded_spans` in the table JSON says which repeats were written, not
  printed. **`html_tables` is not a substitute**: it returns the cells each `<tr>`
  holds, so every row a span reaches is short and its values sit under the wrong
  header. The grid audit was reading all 748 that way; aligned, text-only findings on
  them go from 655 to 649, and keeping `<sub>`/`<sup>` in the cell text as the GFM path
  does takes them to 591. **`audit_running_text_rows` stays GFM-only, measured**:
  including the HTML-only tables takes its findings from 34 to 70, and the new ones
  are spanning sub-headings a series of tables shares (`Nonrelativistic, valence
  correlation`, `P = 10 MPa (100 bar)`), which three distinct pages does not separate
  from a running line. `audit_scanned_tables` would newly reach none of them.

- **A sign the engine detached still belongs to its number, and a range does not.**
  `merged_cells` skips a cell whose whitespace-separated parts are not all numbers,
  and the engine renders a page's `−3383.702155` as `- 3383.702155` — a lone `-` is
  not a number, so a cell holding a whole collapsed column of negatives was never
  examined. s00214-006-0174-5 table 2 flattened ten elements and thirty energies into
  one data row (source 11 rows against engine 2) and raised nothing. Rejoining
  unconditionally was measured and rejected first: it turned `151 - 153` in an
  `exp. ref` column into two collapsed rows. A collapsed column of negatives leads
  with a sign, a range leads with a value, so the rejoin needs `parts[0]` to be one.
  Two tables newly convicted corpus-wide, none lost, labelled set still 1.00/1.00.
- **A table block's `crop_path` means the image is authoritative; `TableData.source_crop`
  does not.** Every table is now cropped so a reader can check the printed region, but
  `crop_path` is load-bearing well beyond emission: it routes the emitter to publish the
  image *instead* of the cells, and marks the block source-dependent for conservation,
  passages, and chunks. `_attach_table_crops` gives every table its `source_crop` and keeps
  `crop_path` only for the tables the old rule selected (no cells, OCR'd scan page, glyph-
  unbacked, or `--table-ocr`, whose independent reader reads that crop).
- **Table artifacts under `data/tables/` carry their own audit header.** They are read away
  from `document.md`, where an unmarked grid presents as a standalone source. The header is
  written during emit from `grid_audit`; `annotate_table_artifacts` runs after the
  conservation pass to add findings that only exist by then. Anything emitted beside content
  as navigation (the `*[pdf2md] table source:*` line) must be stripped in
  `conservation._semantic_output`, or its link labels count as words the source never had.
- **A pdf2md marker above a table is not part of the table's repeated header.**
  `passage_split._split_table` repeats the caption and column header on every continuation
  passage; a marker belongs to the table as a whole and rides only with the first. A caption
  stays in the repeated header, a `>` line or `*[pdf2md]` line does not. When the header
  genuinely cannot fit the budget the split degrades to unheadered rows with a warning
  rather than raising — aborting lost the whole document over one wide table, which cost
  three of ten conversions on the frozen unseen corpus.
- **A printed table row reaches more than one column; a wrapped cell's continuation does
  not.** Row-band counting assumes one printed line per row, which holds for a dense
  parameter table and fails for any table with a paragraph in a cell. Unguarded it reported
  nine merges for a three-row table of model answers, and `merged_rows` was the most common
  finding on a corpus of unseen papers — 13 of 19 flagged tables, of which 11 had cells of
  119-889 characters. Two guards, both needed (10 false positives with only the lane rule,
  6 with only the width rule, 2 with both): a row whose own cell text cannot fit its box is
  excluded, and a printed line reaching fewer than `_MIN_ROW_LANES` columns is a
  continuation, not a row. `row_locator.projection_row_bands` gets this free on the raster
  path because it projects only the panel's leading stripe, where row labels live.
- **Every sweep in the table audit clamps to the engine's cell extent, so a grid that is a
  fragment of its table measures the fragment against itself.** `_covers_little_of` refuses
  when the cells span under half the block's region in either axis; healthy grids span 0.79
  to 1.0 (median 0.95 across 95 tables), and the one fragment measured 0.09. Found by
  running two engines over the same corpus and asking where they disagreed.
- **Header exclusion uses `column_header`, not `header`.** `RawCell.header` is
  `column_header or row_header`, and a table whose leading label column is a row header has
  *every* row looking like a heading — which switched merge counting off entirely on 32 of
  95 tables measured. `_header_rows` uses column headers only, falling back to row 0 when
  the engine names none (every table has a heading, and a two-line heading is what the
  exclusion exists for). After the fix: 0 of 86.
- **A column whose cells all hold the same count of values is collapsed.**
  `_numeric_columns` needs most cells to be a *lone* number, so it cannot see a column where
  *every* cell was merged — none is ever lone. Consistency is the signal instead.
- **A cell holding many values is a collapsed column whatever its column looks like.**
  `merged_cells` normally needs the column to be numeric — three lone numbers elsewhere in
  it — which a table flattened to *one* data row can never satisfy. And the row-band check
  can't help there either: a cell holding eleven rows of content overruns its box, so the
  wrapped-cell guard excludes it. So the cell's own contents are the only evidence left,
  and four or more whitespace-separated values in one cell stands on its own.
- **A drawn grid is one path of many closed rectangles, which `_is_rect` does not
  catch.** It spans the plot and is not flat, so nothing else stopped it either: that
  same figure shipped its gridlines as a 60-point series at confidence 0.999, and only
  after the frame guard removed a bogus panel that had been holding its confidence
  under the floor — a fix making a different defect visible. `_axis_aligned` requires a
  *share* (`_AXIS_ALIGNED_SHARE` = 0.9) rather than all segments, because concatenating
  disjoint subpaths leaves a jump between each rectangle and the next: 57 of that path's
  59 segments are axis-aligned and the 2 that are not are those jumps. Measured over
  every candidate path in the labelled figures the distribution is bimodal — 45 at or
  below 0.3, 12 at 1.0, nothing between 0.6 and 1.0 — so the rule sits in an empty band.
  Bars are axis-aligned too; removing them here is what lets them reach `_bar_series`.
- **`eval_table_rows_precision.py` counts printed lines, and a line is not a row.**
  Poppler and the ink projection both count lines, so on a table whose cells span
  several lines they agree with each other and neither says anything about whether
  the grid is right: Intro-to_Relativistic-QC table 28 reads 34 lines for 9 logical
  rows because its irreps are stacked, and abstaining there is correct. That is why
  the harness's control matters and why its 40 "silent" tables are not a recall gap —
  23 have cells long enough to wrap, 7 have no cells, and the 10 whose cells fit one
  line differ by 1-3 rows, which a caption and a header line inside the region
  account for. The two with a genuinely collapsed grid were the detached-sign case
  above.
- **The panel split refuses a row it cannot place, and the emitter dropped it.**
  `split_repeated_panels` records such a row in `refused_rows` rather than guessing which
  panel it belongs to -- a trailing blank where the neighbouring panel has a value, a row
  key shifted across the boundary -- and `panel_tables` rendered only `panel["rows"]`. On
  ct4c00784's 118-element polarizability table that was 22 printed numbers gone from the
  readable grid with no marker (`53 | I | 32.90(10) | 4.2049(18)`, `59 | Pr | 216(20)`,
  `50.0(20) | 4.464(26)`), while `document.md` presented the panels as the table. Nothing
  else caught it: the block was accounted for, the grid audit was silent, and only
  whole-document conservation noticed the tokens vanish -- which is what a high-severity
  `unexplained loss: 5 word(s), 22 number(s)` was reporting. 4 of 18 panel tables corpus-wide
  refuse at least one row. They are now listed under the panels, never folded back into a
  panel: the split declined for a reason, and guessing would put a value under the wrong
  element. Measured after: 646 source numbers, 0 lost, and the conservation action gone.
  **Everything added beside a table has to be inside a marker or made of the source's own
  words**, or the silent loss is simply traded for pdf2md's vocabulary counted as content
  the page never printed. That caught this change twice: `panel`/`column N`/`why` columns
  (moved into the marker, which `_PDF2MD_MARKER` strips) and then a repeated column header
  (dropped -- the merged grid holds one header row for both panels, so a third copy is an
  addition; GFM demands the row, not its content). `*panel N*` labels are stripped in
  `conservation.semantic_output` for the same reason, keeping any title after the dash,
  which is the table's own.
- **A running footer swallowed into a table looks exactly like the table's own title,
  and only the other pages tell them apart.** A spanning cell renders in GFM as the same
  string in every column, so `data/tables/*.csv` writes it as a full row of repeats:
  `Q. Lu and K.A. Peterson, J. Chem. Phys. (2016)` fills whole rows of the Lanthanides SI's
  basis-set tables, where anyone loading the CSV gets citation strings among the exponents.
  Docling emits no PAGE_HEADER/PAGE_FOOTER block on that document (0 of 430), so there is no
  engine-side truth to consult. Repetition is the discriminator: 118 tables corpus-wide carry
  a fully-repeated non-numeric row, and requiring the same string on three distinct pages
  keeps the 34 that are the SI's footer while leaving Atkins section titles and Slater's
  per-atom headings, which differ page to page. One bundle of 32 fires; no other string does.
  The check needs the whole document, so it runs from `stages._render_assets`
  rather than `audit_table`, and it reports rather than deletes -- the row is still ink the
  page printed.
- **A grid can hold every value and still be wrong, and no textual signal tells a
  listing from a table.** The Lanthanides SI is basis sets typeset as fixed-width
  listings; the engine calls them tables and 91 of 117 carry a structural finding
  (second only to the 1972 OCR-overlay scan; born-digital papers with real numeric
  tables sit at 0-19%). Nothing is lost — 98.9% of value tokens are present, which is
  why numeric conservation reads clean — they are in the wrong cells, and a grid that
  keeps every exponent and loses which coefficient it belongs to is not a usable basis
  set. Two textual discriminators were measured and rejected: printed-lines-vs-engine-
  rows fires on 132 tables across 12 documents (mostly scans whose region overlaps
  prose), and line-shape uniformity catches ten well-formed numeric tables at its
  strictest. So the trigger is `grid_audit["corroborated"]`, the audit's own finding
  that the ink contradicts the arrangement, and those tables ship `printed_lines`
  verbatim beside the grid: 99.0% of value tokens in the emitted grid against 100.0% in
  the listing, in printed order. Evidence beside the table, never the emitted table —
  the same boundary the glyph grid keeps.
- **Marker runs outside the project environment, and supplies no `raw_tables`.** Its JSON
  renderer recurses into a block only when the block's class does not derive directly from
  `Block`, and `TableCell` does, so cells are flattened into the table's HTML and never
  appear as children. Tables therefore arrive as markup (`html_to_gfm`, shared with MinerU)
  and the per-cell glyph verification in `enrich`/`table_audit` has nothing to attach to --
  the same trade the MinerU adapter makes. Marker's Surya also drives a vLLM backend that
  wants a Docker container with the `nvidia` runtime registered; where it is not, start the
  server by hand (`scripts/start_surya_vllm.sh`) and set `SURYA_INFERENCE_URL`.
- **A cell's glyphs are read from its column lane, not its own box.** An engine draws
  the box inside the ink and `_region` keeps a glyph only when its *center* is inside, so
  a tight box truncates the font-decode refill and it writes the short reading over the
  cell: on the GRASP2018 contents pages `12.1` refilled as `12.`, `A.1` as `A.`, `6.10`
  as `6.1`. `enrich._cell_read_boxes` widens each cell to its column's lane
  (`table_rebuild.engine_lane_bounds`, the union of that column's single-column cells --
  column 0 there spans 90.0-122.9 where the cell claims 99.1-117.6) but never past a
  row-neighbour, and processes a row left to right so the bound is the previous cell's
  *read* edge. Both bounds are load-bearing: the neighbour alone pulls a contents page's
  leader dots into the number cell (848 cells corpus-wide read `. . . . . 13` for `13`),
  the lane alone can overlap the next column and claim a glyph twice. Measured after:
  318 cells recover clipped characters, 0 gain leaders, 0 cell pairs overlap more than
  the engine's own boxes already did. Script detection still uses the cell's own box --
  that is about geometry inside the cell.
- **The wrap guard needs an absolute length, not only box overrun.** A cell can overrun a
  narrow numeric column at eleven characters (`0.965 0.969` does), and no eleven-character
  cell is a wrapped paragraph. Without `_MIN_WRAP_CHARS` the guard excluded every row of a
  table whose columns were merely narrow, which silenced both merge checks on a textbook
  row-pair collapse. Measured: collapse tables max out around 21 characters per cell,
  wrapped-prose tables run to a median of 48 and a max of 583.
- **A lane edge that lands mid-value cuts the number in half, and half a number
  parses.** The glyph grid read the region character by character, each joining the lane
  its own center falls in, so wherever the engine's cell boxes are the wrong shape a value
  is split across two cells: a Lanthanides SI table shipped `2.1999000E-01 1` beside
  `.6203900E-06` where the page prints two whole numbers. That is worse than a contaminated
  cell, which at least fails loudly. Assigning whole printed tokens instead repaired 843 of
  1,019 cut numeric tokens over 2,050 corpus grids and turned 919 cells from several
  fragments into one value, with 3 cells changed the other way -- all three a header row's
  `34` correctly separating into `3` and `4`. Characters lost and gained are both exactly
  zero, which is the invariant: the change moves ink between lanes and creates none. A token
  ends at a whitespace glyph, which these PDFs emit at roughly one per four ink characters,
  so most breaks are read off the page; `_TOKEN_GAP_SHARE` covers the documents that
  position their word spaces instead, and 1.5 sits in the valley of a distribution massed
  below 0.5 and again at 2.0 character widths.
- **A second reader is worth having only if its disagreements are usually right.** On 26
  tables MinerU read from three scanned documents (4,032 numeric cells), Tesseract disagreed on
  769 cells and could not place 1,355, and gave the printed value for 2 of 7 known digit
  errors. PaddleOCR-VL 1.8 (`--table-reader-url`) disagreed on 83, could not place 71, and
  got all 7. Checked against the page, 69 of its 77 disagreements in the six dense grids
  were MinerU errors, 3 were its own, and 5 were too worn to call. Two consequences. MinerU
  misread at least 2.2% of those 3,080 cells and 8% of the worst grid, almost always by one
  digit (`2`/`7`, `9`/`4`, `0`/`3`), which the labelled cells had not shown. And 3 wrong in
  77 still rules out replacing a value. `place_reading` finds the row by its *other* cells: a
  match that used the cell in question would move away from the error it is there to find.
- **Docling reads no more than 1,024 cells of a table, and says so only by what is missing.**
  Its structure model stops there. Up to 2.108 the grid cut off at that point came back as
  if whole: one scanned page of about 1,150 printed values gave 918, with 276 cells holding
  several. 2.159 throws such a grid away and hangs the text under a single cell, where
  `iterate_items` also yields it as body text. Read as an ordinary table that was worse: 41,000
  one-number paragraphs from one 99-page scan, and born-digital tables emitted as one cell
  with no finding. The adapter now sets `structure_lost`: the image is the authority, the
  text is kept once as printed lines, and the finding is high. 54 tables in 7 of 37 documents.
