# Gotchas: Metadata

Bibliographic fields, and why page furniture keeps winning.

- **The author line is the block under the title, and so is the affiliation.** Local author
  extraction existed but needed an `Affiliations` heading to bound the region, which one
  corpus document in 37 prints, so 30 of 37 reported no authors at all while naming them in
  the emitted markdown. Anchoring on the title instead covers the rest, but only because the
  name parser is all-or-nothing: the affiliation-bounded reading can collect the parts that
  look like names and drop the others, since nothing else lives in that region, while a line
  chosen for its position cannot -- `Department of Applied Analysis and Computer Science
  University of Waterloo` is otherwise four capitalized words joined by `and`. So one part
  that is not a name disqualifies the line, on an institution word, a function word, a digit
  that survives marker-stripping, or a lowercase initial. The run must also start at the
  first block under the title and continue while each block is names or a bare separator: a
  journal that gives each author its own block with `|` between them yields eight, and
  answering with the first would be a wrong author list, not a partial one (the stranded `2`
  affiliation markers are why the separator pattern takes digits). Measured over 37 bundles,
  10 documents gain a correct author list, none lose or change one. Two books were the only
  false positives, both `VOLUME I` -- a book's front matter is what sits under its title, so
  those words are in the same stoplist as the function words. Slater's real author is one
  block further down and is not claimed: the run starts where it starts. **`_author_names`
  is not a name classifier and must not be used as one** -- it works because of where the
  line sits, not because the text is provably a name. Run over the 157 title candidates in
  the corpus it accepts 36, among them `Attention Is All You Need`, `SELF-CONSISTENT FIELD
  METHODS` and `II. METHODS`, so using it to veto an author-shaped title (`Oleg Borodin*`
  outranks its paper's real title) would take most correct titles with it.
- **A title is more than one word, and it is not the author line.** Measured against the
  DOI registry (`eval_metadata_precision.py`), 11 of 13 checkable titles and 9 of 9 checkable
  author lists already agreed; the two title mismatches are the oracle's own limits, a manual
  citing another paper's DOI and a registry title carrying `<scp>` markup. On a second corpus
  it refuted three, and two were single words -- `AEUROPEANJOURNAL`, `insight`. Of 284
  distinct title candidates corpus-wide, 29 are a single word and not one is a title: section
  headings, journal banners, filenames. Separately, `matches_embedded_author` only caught a
  heading equal to one author's name, so the whole author line (`Qing Lu and Kirk A Peterson
  a)`) sailed past; requiring every *embedded* surname to appear catches it and stays anchored
  on evidence the page did not supply, so it cannot fold back into the heuristics it corrects
  — 3 corpus candidates match, all author lines, no real title. `C3DT50599E 8617..8636 ++`, a publisher production
  string, was left here as a case no rule could be worth; see the next entry.
- **A typesetter's job name in the embedded Title is a class, not a case.** `ct4c00784 1..10`:
  the two dots are the typesetting system's own range mark. Of 725 title candidates over 126
  converted papers 17 end that way, from ACS, RSC and PLoS, and none is a title. It was the
  embedded title each time, so it outranked every printed heading, and the title rides in the
  context of every passage.
- **The heading that wins when the title is missed is furniture, and furniture repeats across
  papers.** AIP prefixes a cover page whose `Articles You May Be Interested In` won on 8
  papers, and with that rejected the advert under it won on 4, so every heading after it on
  that page is dropped; a title printed above it still counts. `I. INTRODUCTION` and `■
  INTRODUCTION` are as generic as `1. INTRODUCTION`, and `A. SCF sets` is as section-like.
- **The word `a` was scored as font damage.** The fragment penalty looked for any lone
  lowercase letter, so `Electrons in a Box` lost 45 points, and so did a title naming the `p`
  or `f` block. Those five letters are exempt; `Qu u an tum` still is not. With the two
  entries above, 46 of 152 documents change title: 41 to the printed one, 5 were wrong before
  too.
- **Repetition is what makes a journal running head *not* the title.** `repeated_heading`
  counted it as support, so `CHARLOTTE FROESE FISCHER` -- the author of a 1972 compilation,
  printed above the text on 30 pages -- was selected as the title at high quality over the
  real one sitting one block earlier on page 1. The two populations do not overlap: across
  the corpus ten correct titles repeat on exactly two pages and that one wrong title on
  thirty, so `_RUNNING_HEAD_PAGES = 4` sits in an empty band. A book whose title is also its
  running head is exempt by being the document's first heading. Two other shapes reach the
  same ranking as clean text and are now rejected outright rather than scored: a journal's
  own citation line (`Palestine Technical University Research Journal, 2026, 14(02),
  159-176` -- two of year, `NN(NN)`, trailing page range; 1 of 157 corpus candidates), an
  embedded Title that is only an identifier (`doi:`, `PII:`), and a candidate with no
  letters at all (`3.3, 3.5`, a stray CR-category fragment, beat `MARCHING CUBES: A HIGH
  RESOLUTION 3D SURFACE CONSTRUCTION ALGORITHM` on an equal score because digits sort
  first). Measured over 37 bundles, two
  titles are fixed, two stay wrong (one at lower confidence), none regress. **Printed order
  is not the tiebreak** -- it looks obvious and costs three documents: journals print `OPEN
  ACCESS`, the journal name, and `Supporting Information for:` above the title, so
  first-heading-wins fixes one paper and breaks three.
