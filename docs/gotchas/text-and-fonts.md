# Gotchas: Text & Fonts

Characters the engine loses, and what is worth repairing versus reporting.

- **A `±` can be a `+` with a line drawn under it, and then no glyph check can see
  it.** A word processor without the character draws the minus as a path. The text
  layer says `+` and is right, the engine emits `0.9034 + 0.0005`, and word recall,
  symbol loss and the table cell check all compare against that same `+` and agree.
  `plus_minus.underlined_plus` reads the path instead: a rule at most 1.5 points tall,
  0.8 to 2.0 glyph widths wide, whose top is within one glyph height below the ink,
  covering the glyph, and not continued by another rule on the same line. Over 163
  documents (5,470 pages, 29,964 `+` glyphs) it fires on 60, all in the one supporting
  information file that sets its uncertainties this way, at 1.31-1.33 widths and 0.51
  heights every time. That clean a result is what makes this a repair and not a
  report -- but only where no choice is involved: every `+` in the block or cell is
  underlined and the text holds as many `+` as the region. Anything else is counted
  and raised as a high review item, since which `+` in the text is which glyph is an
  alignment. Other glyphs carry an own-width rule all the time (53 times under a `1`
  and 37 under a `Z` in a 47-document subset, by a looser form of the same test), so
  nothing is concluded about any character but `+`. Top-level page objects only: a path inside a form XObject reports
  bounds in the form's coordinates.

- **Broken-font text (dingbat mojibake) is repaired from pdfium, not the engine.**
  A font with no usable ToUnicode CMap makes Docling's default backend emit symbol-
  font garbage (`/a114❛❝...`); pypdfium2 decodes it correctly. `enrich.py` detects
  garbage prose (`legibility.is_garbage`) and refills it from `PageChars.text_region`.
  A block that's still garbage after the refill is flagged `illegible` by `emit.py`,
  never emitted as prose. The font's ﬀ/ﬁ/ﬂ ligatures also lack ToUnicode, but pdfium
  surfaces them as C0 control bytes (TeX OT1 slots, `\x1b`-`\x1f`), not dropped, so
  `normalize.expand_ligature_glyphs` maps them back to ff/fi/fl/ffi/ffl (and `\x02`
  soft-hyphen → join) in `clean_reading` before the control-strip — deterministic, no
  dictionary.
- **A two-character block that will not decode is a marginal mark, not lost prose.** A
  journal prints a decorative glyph at the bottom of every page in a font with no usable
  encoding; `is_garbage` fires on it and `emit` called it `illegible text layer` at high
  severity, which put five of them at the top of an otherwise clean paper's review queue --
  every high item ejic202100500 had. Corpus-wide 17 of 79 illegible flags are blocks of two
  characters or fewer. The block still gets a marker and stays accounted for; what changes
  is the claim, `undecodable fragment` at informational/low, so `illegible_blocks` counts
  paragraphs a reader actually lost. Measured on that paper: 6 high items to 1, and the one
  left is a real recall finding. `legibility.MIN_JUDGED_CHARS` is the floor -- the third
  check to need one, after `reading_order._MIN_FLOW_CHARS` and `enrich._FRAGMENT_CHARS`,
  which keep their own because they ask different questions of a short block.
- **A block of one or two characters is a shattered fragment, not content.** Docling
  breaks a display equation into per-glyph `paragraph` blocks -- one Atkins page yields
  `A`, `d`, `G`, `dx`, `=m`, `p`, `,` as fourteen of them -- and emits them after the
  prose they sit above. Three checks had to learn this separately. `reading_order`
  excludes them from the flow (`_MIN_FLOW_CHARS`), via `_flow_blocks` so the order and
  split-line checks cannot disagree about what a block is again: 20 order findings and 26
  split-line findings cleared, and 3 order findings *revealed* where fragments had been
  padding the ordered run. `record_block_recall` skips them when the source region is as
  small as the output (`_FRAGMENT_TOKENS`, `_FRAGMENT_CHARS`) -- both sides must be tiny,
  so a region holding a hundred words that emits two characters is still a catastrophic
  loss, which is what keeps table blocks measured against their markup.
- **wordninja splits words it has not met, and science is made of them.** The re-split of
  RapidOCR's run-together words kept any split whose pieces were three letters or a known
  short word. Over 28 scanned documents that made 2,110 splits, and most were damage:
  `trans membrane` (41 times in one paper), `pseudo potentials`, `Act a`, `Cho thi a`. It
  also hid the term from `find`. A split now needs its content words printed alone elsewhere
  in the same document (the test `religature` already used), or function words joining
  everyday ones on a page too glued for that. 178 remain and nearly all are right. Trying
  three-letter content words in the second case added nine splits, and eight were wrong
  (`at ten lion`). A hyphenated part is not a word standing alone: `trans-membrane` must not
  license `trans membrane`.
- **Language is read from function words, before splitting.** The splitter ran on French
  unless someone passed `--no-word-split`. English scans hold at least 0.18 of a small set of
  function words, run-together lines included, and French at most 0.003, so the 0.05 floor in
  `reads_as_english` sits in an empty band. Only French was available to measure; German is
  covered by a unit test on invented text.
- **A Mathematical Pi font says which key was typed, not which sign it printed.** AIP papers
  of about 2000 set `−`, `=`, `±`, parentheses and Greek from MathematicalPi and
  Universal-GreekwithMathPi, and give neither a Unicode map. PDFium reads `-0.14` as
  `2 0.14` and `(6)` as `~6!`. Docling 2.108 read them the same way, so the cell check agreed
  with it; 2.159 decodes them, and one paper went from 14 to 208 "mismatches", all of them
  the check's own. `pi_fonts.decoded` maps the codes by font name inside `PageChars`, which
  took that paper to 0 and a second from 19 to 0. Only codes compared with the rendered page
  are in the table. Do not add one by guessing from context, and do not decode a font that
  renumbers its codes from 1 in each file (one paper here does): the same code is a
  different sign in the next document.
