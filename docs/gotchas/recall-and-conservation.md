# Gotchas: Recall & Conservation

Token-level signals: what the page printed against what was emitted.

- **Word recall measures the emitted text against a *script-split, hyphen-joined* reading
  of the region.** Both sides get the same tokenization or the metric reports its own
  artifacts: the layer glues a reference marker onto its base word (`technetium67`) where
  the output separates it, it breaks a word across a line with a soft hyphen the font
  can't decode (U+FFFE, U+00AD, `\x02`) where the emitter rejoins it, and script tags
  become a space on the output side to match the split source. Before those three, ten of
  eleven low-recall blocks on a clean paper were metric bugs. A fourth: the layer *glues*
  words the output separates (`carlocalculations`, `articlesyoumaybeinterestedin` -- a
  journal that draws a heading with no space glyphs glues all of it), so `_split_glued`
  splits a source word into output words that actually sit adjacent, the mirror of
  `_rejoin_split` and validated the same strict way. That alone took low-recall blocks
  from 919 to 372 corpus-wide, the Atkins textbook from 628 to 168. A run may also
  match *reversed*, which is what bidi does to one: the first right-to-left document
  measured here reads `اسةمنالم` in its region where the output has the three words
  the other way round. Same claim about the same words, not a weaker one -- the
  pieces must still be adjacent and still concatenate exactly -- and measured before
  it went in: 8 of 40 Arabic blocks improve, 2 of 1002 Latin blocks improve, nothing
  gets worse. The former list-number exemption was removed after source review
  showed lost checklist and citation identities. Docling's separate marker now
  survives in block text and retrieval output; Markdown renders it literally
  inside a bullet. Missing numbers follow the ordinary recall threshold, not a
  blanket informational exemption. See the
  [identifier regression](../missing-content-pilot.md#list-and-citation-identifier-follow-up).
  Recall's earlier measured precision against an independent reader (poppler, `eval_recall_precision.py`)
  is 0.72-0.74 over the 36-document corpus (0.79 was the same measurement on the smaller
  earlier one; four seeds span 0.01, so the move is composition, not sampling), and the
  corpus now raises 124 recall actions where it once raised over 1,200. That harness now
  samples the band *above* the flagging threshold too, as the control it never had:
  precision says how many flags are real and nothing said how much loss went unflagged.
  Above the threshold poppler shows a median of 0 content words missing (p75 1, and 4%
  of blocks missing five or more), against a median of 2 and p75 6 for confirmed flags
  below it -- so the silent side is genuinely quiet and the threshold separates the two
  populations. `strict` is the same
  comparison without diacritic folding; the gap is accent damage (`Co te` for `Côté`),
  which is a real defect but a different one from a missing word and stays informational.
- **Conservation compares a block against its own rendered markup, so both sides must be
  normalized the same way.** `token_accounting` runs `_semantic_output` over the source as
  well as the output. Without it an HTML table's `td`/`tr`/`tbody` counted as source words
  and were stripped from the output — one 29-row table reported losing 471 words — and every
  `<sup>` in a prose block cost two phantom words. On a clean paper that was 25 of 25
  conservation flags. Anything emitted beside content (the `*[pdf2md] table source:*` line,
  a marker and its blockquote continuation) is stripped from both readings.
- **One symbol loss reads as ordinary text afterwards, and it is the comparisons.** The
  check already names the characters -- `symbols dropped: the page prints ≥ in this
  block` -- so the defect was never generic; what was wrong was the severity. Losing a
  `Σ` or a `∆` leaves visible nonsense and a lost `±` leaves `9.3 0.2`, two numbers and
  no operator, both of which a reader catches. Losing the `≥` in `restricting the ratio
  between two exponents to be ≥1.6` emits `to be 1.6`: a fluent sentence asserting an
  exact value where the page printed a floor, which for a citation check is the opposite
  claim. `_BOUND_OPERATORS` is therefore high severity and the rest stays medium -- 4 of
  71 corpus findings carry one, so it promotes a handful rather than reclassifying the
  check, and on the one paper affected the marker went from fourteenth in a queue of
  equals to the top. `±` and `∝` are deliberately out: they are relations, but their
  loss is visible, which is the same argument that keeps dashes out of `_SYMBOLS`
  entirely. ASCII `<` and `>` belong in the class by that argument and are not in it:
  they sit outside `_SYMBOLS`, and adding them means first stripping the emitted side's
  `<sup>` markup, which would otherwise supply phantom angle brackets and mask the very
  loss being looked for. The severity is read from a `comparisons` key on the payload,
  not by parsing the human-readable `symbols` string.
- **Word recall cannot see a dropped symbol, and its threshold is not the problem.**
  A 200-word paragraph that loses one `χ` scores 0.995 and passes the floor, which is
  correct -- one word in two hundred is not a lost paragraph -- so the signal has to be its
  own. Over the 28-paper corpus at default settings, 40 blocks across 4 documents drop 87
  Greek letters and math operators from the emitted prose (σ×15, θ×15, °×13, ρ×11, ∆×8,
  α×7, ∞×6, χ×5) and only 4 of those blocks were low-recall as well. It changes meaning:
  `where χ is the van der Waals radius` emits as `where is the van der Waals radius`, and
  one block emits `Dc MX` for the printed `Δχ MX`, which reads as ordinary text and is
  worse. The check can be exact because the character class is narrow -- dashes are
  deliberately out, since `−` emitting as `-` is normalization and a class holding both
  loss and normalization needs a threshold. It is engine-side (the symbols are already
  gone from `base-state.json`), so `record_symbol_loss` reports and never repairs: that a
  `χ` is missing is certain, where to put it back is not. Measured against poppler
  (`eval_symbol_precision.py`): precision **0.97**, 39 of 40 findings corroborated by a
  second reader, stable across four seeds. The one refutation is a `°` pdfium resolves and
  poppler does not. The control matters as much -- of 356 unflagged blocks poppler shows a
  missing symbol in 1, so 0.3% of symbol loss goes unraised, which for a check this narrow
  was the likelier failure. The record writes `χ (4)`, never `χ×4`: `×` is itself one of
  the symbols reported, and using it as a separator made two of the harness's own
  refutations a parsing collision rather than a disagreement.
- **Recall is not claimed where a neighbour actually accounts for the missing words.**
  The metric compares a block's text against the glyphs in its box, which assumes the box
  is that block's alone. Across 951 prose blocks the median overlap with a neighbour is
  zero and the 97th percentile 0.085, so `_AMBIGUOUS_REGION_SHARE = 0.15` is far outside
  normal. Overlap alone is not enough to excuse a loss, though: the guard's claim is that
  a missing word may belong to the neighbour, and `_record_neighbour_attribution` checks
  it. Of 63 findings the overlap once silenced, 20 had every missing word present in an
  overlapping block and 16 had none of them anywhere -- and poppler, reading the same
  regions independently, corroborated 19 of the 24 it could judge, the same rate as the
  findings the check does raise. Suppressing those was hiding content, not deferring on
  it, so `missing_in_neighbour` now gates the note. This is the honest form of the
  admission `quality.py` already makes about region-boundary accuracy.
- **`--force-ocr` re-OCRs the page and suppresses the glyph layer.** For a PDF whose
  embedded text is itself bad OCR, the engine OCRs full pages (`force_full_page_ocr`) and
  `GlyphIndex(force_ocr=True)` reports every page as having no text — so the doc is treated
  as a scan and the glyph-based refill/religature/script overlay are skipped (they'd re-derive
  from the bad layer). The engine's fresh OCR text stands; pair with `--ocr-page-vlm` for a
  full-page vision transcription. **It reaches the external engines too, and Marker needed
  it**: without it Marker reuses an embedded OCR layer block by block, and on a scanned
  Critical Stability Constants page kept Acrobat's layer for one table of two, splitting
  every log K at its decimal point (`2 | .26a`). Marker gets `--strip_existing_ocr`, not its
  own `--force_ocr`, which skips layout detection and rebuilds pages from full-page OCR.
  MinerU gets `-m ocr` in place of its `auto` method. **Marker 2.0.0's strip path is broken
  under its own pins**: it calls `PdfObject.get_pos()`, which pypdfium2 5 renamed
  `get_bounds()`, and marker-pdf 2.0.0 requires pdftext 0.7, which pins pypdfium2 5.10.1. It
  crashed 20 s into a 510-page scan, on the first page with a named embedded font and an
  image. A launcher aliasing the name before importing marker fixes it; `_failure` says so.
- **A layer that spells symbols with letters passes every per-character test and is
  still nonsense.** `is_clean` looked for unmapped glyphs (C0/C1 controls, U+FFFD),
  which a font substituting *ordinary letters* for symbols sails through: Wiley
  draws `(14)` as `ð14Þ` and a square root as a run of `ffi` ligatures. The
  equation is then convicted for disagreeing with a broken reference. 101 of 383
  equation regions carry one of the two signatures, in Wiley and in an ACS review,
  so it is a font property and not a publisher's; of the 19 suspect equations whose
  layer was called fit, 11 carry one and are now informational, leaving 8 genuine
  candidates. This is a classification change, deliberately: dropping `ðNÞ` from
  both sides of the *comparison* was measured and rejected (71 equations improved,
  93 got worse), because removing a token both sides carry only lowers the ratio.
