# Gotchas: Equations

What the LaTeX claims, and when the page cannot judge it.

- **Formula enrichment** (`Config.do_formula_enrichment`, default on) turns
  equations into LaTeX but is slow (minutes for equation-heavy papers). Off →
  equations aren't transcribed, so each is cropped to an authoritative image
  (`_eq_crops` crops any equation with no text, not just low-confidence ones) and
  emitted as `![equation](...)`, never a bare "empty equation block". `--no-formula`
  is the CLI lever.
- **Time a Docling upgrade with formulas on.** 2.159 read the same LaTeX five times slower
  (33 equations, 157 s against 30 on an RTX 4090), because its request for the token cache
  was dropped on the way to transformers 4. A 504-page comparison with formulas off showed
  nothing. `_use_formula_cache` sets it on the loaded model, warns when the model is not
  where it looks, and an integration test loads the real one.
- **A recovered equation number is the page's own, and read as an invented value.**
  `emit` renders it as `\tag{N}` but it lives in `Block.extra`, not in the block's text, so
  the comparison saw a number in the output with no source. 12 of the 17 conservation
  actions on a 28-paper run at default settings were that and nothing else, which on one
  paper meant 6 findings where the honest count is 0. The number joins the source side
  rather than being stripped from the output -- it *is* printed on the page, which is why it
  was recovered -- so every other number stays strictly compared.
- **`Equation text coverage: none (0/11)` does not mean no equation was extracted.**
  The row counts only equations whose text stands without the crop, so a scan whose every
  equation carries LaTeX under an authoritative image scores zero and reads like total
  loss. Measured over the corpus, *every* formula-enabled document transcribes 100% of its
  equations -- 11 of 11, 41 of 41, 194 of 194, 66 of 66 -- and what varies is only how many
  the page's own text layer could confirm. The opposite cause exists and needs the opposite
  sentence: with `--no-formula` nothing is transcribed at all (0 of 1848 on one book), and
  the two are indistinguishable from the ratio alone, which is why `DocumentProfile` now
  carries `equations_transcribed` beside the image-backed count.
- **A page whose text layer is scrambled cannot judge an equation, so its
  disagreement is not evidence.** `enrich` already records whether the layer was
  clean and in reading order (`Block.extra['ordered']`, from `is_clean` +
  `SCRAMBLED_ABOVE`) to decide whether to *show* it as a hint; `emit` now uses the
  same signal to decide what the finding may *claim*. Measured over the equations
  in bundles converted with formula enrichment on, 52 of 61 `suspect` verdicts came
  from a layer already marked unfit, so the finding reads "equation not verifiable"
  and rides as informational rather than asserting the extraction is wrong. It is
  informational because nothing is withheld: all 494 equations on formula-enabled
  documents emit their LaTeX, and the 277 that are image-backed carry the `$$` block
  under the crop. What is missing is a verdict, for a reason belonging to the page.
  Raised as an action it was 231 entries across the corpora, 78 in one 25-page maths
  paper. Agreement
  from an unfit layer still counts (9 equations verify that way), which is why the
  cross-check keeps running against it -- the asymmetry is the whole point. **A
  scanned page is the stronger form of the same case and was getting the harsher
  verdict**, purely because it carries no `text_layer` key to test: there is no layer
  at all, so nothing can judge the LaTeX, and the finding asked a reader to check the
  extraction against a reference the page does not have. Over 28 papers at default
  settings that was 57 of the 120 image-backed equations, every one on a scan.
  `_UNTERMINATED_ENVIRONMENT` also drops a runaway `\begin{array} { c c c ...`
  that never closes (3 of 158 equations): a 4075-character spec reached the token
  set as one 1000-character `cccc...` counted as missing content.
- **Equation confidence + image-backing live in `enrich.py`/`confidence.py`, not
  the engine.** When the engine's LaTeX disagrees with the text layer (or a scan
  has none), the equation is cropped to an authoritative image and the text rides
  as a flagged hint. `--transcribe` re-OCRs that crop with Surya (`transcribe.py`).
