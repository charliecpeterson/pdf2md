# Gotchas: Figures

Reading data off drawn geometry, and refusing to when it cannot be calibrated.

- **A curve read at its Bezier control points can miss the curve entirely.** pdfium
  reports a cubic as three BEZIERTO segments — two control points and the endpoint —
  and `_segment_points` appended all three as if they were data. A curve drawn as many
  short Beziers hides the error, which is why the aggregate never showed it; a curve
  drawn as a few long ones is all error. Atkins Fig. 3.4 is `ln(Vf/Vi)` and came back
  with (2.95, 1.86) where the printed curve passes through (2.95, 1.08). Flattening at
  `_BEZIER_STEPS` = 8 tracks it to within 0.01-0.08 across the range.
- **The tier that cannot see colour cannot assign a second axis, so it withholds.**
  A figure reaches `vector_ocr_digitize_page` precisely because its tick text is
  outlined to paths — which is also why it has no text objects and no colours to match
  a curve to a scale. `_fit_right_axis` (shared with the vector tier) detects the axis
  from the OCR'd ticks, and the tier then returns an empty candidate with a note rather
  than mapping everything on the left scale: wires-2020 #/pictures/47 was shipping its
  right-hand bars out by a factor of ten (1 of 5 labelled anchors), and Atkins
  #/pictures/1248 both its E/V and P/(W cm⁻²) curves on the E/V scale. 2 of 15 OCR-tier
  extractions withheld. **A tick nearer another frame's left edge than this frame's
  right edge is that frame's axis** — side-by-side panels put the next panel's y axis
  squarely in the band, and without that exclusion wires-2020 #/pictures/26 (two parity
  plots, 3 of 4 anchors) was withheld too. Colour cannot always resolve it even when
  available: #/pictures/47 uses the same five bar colours on both scales, split only by
  category group, which is why withholding rather than guessing is the rule.
- **A figure with two y scales is drawn so a reader can tell which curve is which, and
  colour is how.** `_fit_ticks` looks only left of the frame and `_neighborhood` reaches
  barely past its right edge — both deliberate, to keep a neighbouring subplot's labels
  out of the fit — so a right-hand axis was invisible and every series got the left
  scale. Atkins Fig. 5.1 shipped its ethanol curve, truly 52.3 to 58.1, as 13.6 to 19.7
  at **confidence 1.0**. `_right_axis_ticks` reads text *objects* (only an object carries
  a colour) in a band bounded by the frame's own width, `_second_y_axis` fits them, and
  `_panel_series` routes a series to the right calibration when its stroke colour matches
  the right ticks' colour: on that figure the right ticks, the word "Ethanol" and its
  curve are all `(113, 45, 125)`. All four anchors now match within 0.12 on a 4-unit
  axis, and the range check is measured before the right-axis series join, or they would
  be convicted for being on the axis they belong to. Watch the adjacent trap: `fit_axis`
  preferred a log fit that beat linear by `1e-6`, and 54/56/58 came back "log" because
  log10 is locally linear over a narrow range and the printed ticks are 5% unevenly
  spaced. `_LOG_MARGIN` is 0.01 — a real log axis fits a line terribly, so the margin
  costs nothing.
- **A figure's own printed text (caption, axis titles, tick labels) is recovered
  model-free.** The Docling adapter scoops the figure's text items (which Docling
  attaches to the Picture, not the body) into `labels` via `_recover_figure_text`.
  For a *scanned* figure a default post-render pass (`_ocr_scanned_figures`, gated by
  `config.ocr_figures`) re-OCRs the crop upright with `figure_labels_ocr` — the engine
  reads a sideways scan's small text as garbage, so it tries all four 90° rotations and
  keeps the most legible. `--figure-labels` supersedes both with the vision read. Finally
  `_promote_figure_captions` lifts a 'Fig N.' line out of those labels into `caption`
  (`extract_caption`), so a scan's caption renders as the figure's visible caption; a figure
  with a Docling-supplied caption already is left alone.
- **Docling 2.159 leaves some of a plot's text in the body.** 2.108 attached it to the
  Picture. Over 29 papers, body blocks inside a figure's box went from 5 to 33: ticks (`70`),
  legend entries (`BLYP`) and data markers from a symbol font (`■`), one of which made a
  clean paper report an illegible block. `_recover_figure_text` now takes a paragraph of up
  to six words whose centre is inside a figure back into that figure's labels. All 30 blocks
  that short were plot text. The other three were two author lists and a caption, under a
  figure box the layout model had drawn too large, which is why the length limit is there.
- **Write bundle images through `render.save_image`, and send them to a model through
  `render.png_bytes`.** Pillow saves WebP lossily unless told otherwise, and WebP has no image
  over 16,383 pixels on a side, so a direct `.save("x.webp")` either alters the evidence or
  fails. Model servers differ in which formats they decode, so they get PNG, and the vision
  cache hashes those PNG bytes, which keeps answers cached before the change valid.
