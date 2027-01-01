"""Normalize text-extraction artifacts.

Some PDFs use symbol fonts whose glyphs Docling can't map to Unicode, so it emits
the raw Adobe glyph name instead (e.g. `/Delta1`, `/Pi1`). Common in chemistry and
physics papers (Greek term symbols, ΔfH). We map the Greek-letter glyph names back
to their Unicode characters. HTML tags (`</td>`, `</tr>`) are untouched since none
are Greek-letter names.

Docling also occasionally emits an orphaned combining mark (a lone U+0338 long
solidus overlay, say) where a base glyph was struck through or dropped; with
nothing to combine onto it renders as a stray slash. We strip those.
"""

from __future__ import annotations

import functools
import itertools
import re
import unicodedata

_GREEK = {
    "Alpha": "Α", "Beta": "Β", "Gamma": "Γ", "Delta": "Δ", "Epsilon": "Ε",
    "Zeta": "Ζ", "Eta": "Η", "Theta": "Θ", "Iota": "Ι", "Kappa": "Κ",
    "Lambda": "Λ", "Mu": "Μ", "Nu": "Ν", "Xi": "Ξ", "Omicron": "Ο",
    "Pi": "Π", "Rho": "Ρ", "Sigma": "Σ", "Tau": "Τ", "Upsilon": "Υ",
    "Phi": "Φ", "Chi": "Χ", "Psi": "Ψ", "Omega": "Ω",
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε",
    "zeta": "ζ", "eta": "η", "theta": "θ", "iota": "ι", "kappa": "κ",
    "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "omicron": "ο",
    "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "upsilon": "υ",
    "phi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
}

# Longest names first so "Sigma" wins over a shorter prefix; the optional trailing
# digits are the font's subset variant marker (Delta1), and the `\b` alternative
# requires a word boundary so "/pictures" (pi + "ctures") never matches.
_GLYPH_RE = re.compile(
    r"/(" + "|".join(sorted(_GREEK, key=len, reverse=True)) + r")(?:\d+|\b)"
)


def unglyph(text: str) -> str:
    if "/" not in text:
        return text
    return _GLYPH_RE.sub(lambda m: _GREEK[m.group(1)], text)


def strip_orphan_combining(text: str) -> str:
    """Drop combining marks with no base char before them (string start or after
    whitespace). A legitimate base+mark pair (≠, an accented letter) is kept."""
    if not any(unicodedata.combining(c) for c in text):
        return text
    out: list[str] = []
    for c in text:
        if unicodedata.combining(c) and (not out or out[-1].isspace()):
            continue
        out.append(c)
    return "".join(out)


def normalize_text(text: str) -> str:
    return strip_orphan_combining(unglyph(text))


# Control chars a symbol font maps glyphs to (a list bullet -> U+0015, say); pdfium
# surfaces them literally in a text-region reading. Excludes the whitespace controls
# handled by the collapse that follows.
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")

# A TeX text font (Computer Modern / OT1 encoding) puts its f-ligatures and the
# discretionary hyphen in the C0 control range with no ToUnicode entry, so pdfium
# surfaces them as raw control bytes. Without this they'd be stripped to spaces by
# _CONTROL, manufacturing "rst"/"con guration"/"di erence" from first/configuration/
# difference. Expand them to letters BEFORE the strip — deterministic.
# (OT1 ligature slots 0x0B-0x0F, here offset into 0x1B-0x1F.)
_GLYPH_LIGATURES = {
    0x02: "",  # discretionary hyphen at a line break -> join the word (practi-cal)
    0x1B: "ff", 0x1C: "fi", 0x1D: "fl", 0x1E: "ffi", 0x1F: "ffl",
}
_LIGATURE_BYTE = re.compile(r"[\x02\x1b-\x1f]")


def expand_ligature_glyphs(text: str) -> str:
    r"""Map a broken TeX font's control-byte f-ligatures back to letters.

    Only inside a word. The same slots mean other things in other TeX fonts --
    0x1C is `fi` in an OT1 text font and the relation the maths font draws for
    `\ll` in cmsy -- and the encoding is not recoverable from the byte. A
    ligature is always part of a word, so a byte with no letter or digit on
    either side is something else and is left for `_CONTROL` to strip. Without
    the guard, `Normally M <0x1c> N` in a 327-page manual came out as
    `Normally M fi N`."""
    def expand(match: re.Match) -> str:
        index = match.start()
        before = text[index - 1] if index else ""
        after = text[index + 1] if index + 1 < len(text) else ""
        if not (before.isalnum() or after.isalnum()):
            return match.group()
        return _GLYPH_LIGATURES[ord(match.group())]

    return _LIGATURE_BYTE.sub(expand, text)


def clean_reading(text: str) -> str:
    """Flatten a pdfium text-region reading into single-line prose: drop the raw
    line breaks and stray control-mapped glyphs a multi-line block carries, collapse
    runs of whitespace. Used when refilling a block whose engine text was symbol-font
    garbage from the (clean) pdfium glyph layer."""
    return re.sub(r"\s+", " ", _CONTROL.sub(" ", expand_ligature_glyphs(text))).strip()


def clean_preformatted(text: str) -> str:
    """Like `clean_reading` but keep the line breaks — for console/ASCII blocks whose
    meaning is the layout. Strips control-mapped glyphs and trailing space per line."""
    lines = [_CONTROL.sub("", expand_ligature_glyphs(unglyph(ln))).rstrip()
             for ln in text.splitlines()]
    return "\n".join(lines).strip("\n")


# A ligature cluster left stranded between two word-fragments by a stray space.
_LIG_SPLIT = re.compile(r"(\w+) (ff|ffi|ffl|fi|fl) (\w+)")


def has_split_ligature(text: str) -> bool:
    return bool(_LIG_SPLIT.search(text))


def vocabulary(reference: str) -> set[str]:
    """Alphabetic words in a reference reading, ligatures folded (ﬀ -> ff) so a
    rejoined ASCII word matches."""
    return set(re.findall(r"[A-Za-z]+", unicodedata.normalize("NFKC", reference)))


def religature(text: str, words: set[str]) -> str:
    """Rejoin a ligature Docling split with a stray space ('di ff erent').

    Some publishers (ACS) encode ﬀ/ﬁ/ﬂ and Docling emits the decomposed letters
    flanked by spaces. `words` is the vocabulary of pdfium's reading of the
    document, which keeps the word intact. A join is applied only when it
    reconstructs a word the document actually contains, so a real boundary ('off
    the', 'cutoff value') is never fused — the validation, not a heuristic, is what
    makes this safe."""
    if not _LIG_SPLIT.search(text):
        return text

    def merge(m: re.Match) -> str:
        left, lig, right = m.groups()
        if left + lig + right in words:        # ligature sits mid-word
            return left + lig + right
        if left + lig in words:                # ligature ends the left word
            return f"{left}{lig} {right}"
        if lig + right in words:               # ligature starts the right word
            return f"{left} {lig}{right}"
        return m.group(0)                       # unconfirmed: leave it split

    prev = ""
    for _ in range(8):  # fixpoint: a fixed word can be the left of the next split
        prev, text = text, _LIG_SPLIT.sub(merge, text)
        if text == prev:
            break
    return text


# A word broken by a stray space that no ligature explains — the other way the
# text layer fractures a word, e.g. a dropped diacritic ('Löwdin' -> 'Lo wdin').
# Right piece is lowercase so a sentence boundary or proper noun ('New York')
# never matches.
_WORD_SPLIT = re.compile(r"\b([A-Za-z]{2,}) +([a-z]{2,})\b")


def has_split_word(text: str) -> bool:
    return bool(_WORD_SPLIT.search(text))


def rejoin_split_word(text: str, words: set[str]) -> str:
    """Rejoin a word the text layer split with a stray space, validated the same
    way `religature` is: join only when the LEFT piece (the stem before the break)
    is not a word the document uses on its own, yet the joined form is. So
    'Lo wdin' -> 'Lowdin' ('Lo' is a stem fragment), but 'of the', 'data set' and
    'non linear' (left piece is a real word) are left untouched. The stem is the
    reliable signal: a consistent split puts the broken *tail* ('wdin') into the
    vocabulary, so guarding on the tail would silently stop firing."""
    def merge(m: re.Match) -> str:
        left, right = m.groups()
        joined = left + right
        return joined if left not in words and joined in words else m.group(0)

    return _WORD_SPLIT.sub(merge, text)


_SPACE_AFTER_COMMA = re.compile(r"([,;])(?=[A-Za-z])")
# A sentence stop between a lowercase and an uppercase letter ('marker.The'). The
# lowercase-before guard protects acronyms ('N.A.C.A.') and the digit-neither guard
# protects decimals/versions ('3.5', 'v2.0'), which never sit between lower and upper.
_SPACE_AFTER_STOP = re.compile(r"(?<=[a-z])([.!?])(?=[A-Z])")


def space_after_punct(text: str) -> str:
    """Insert the space RapidOCR drops after punctuation inside a scanned line: after a comma or
    semicolon before a letter ('ramp,toward' -> 'ramp, toward'), and after a sentence stop that
    sits between a lowercase and an uppercase letter ('marker.The' -> 'marker. The'). The guards
    leave a thousands/decimal comma ('3,000'), an acronym ('N.A.C.A.'), and a version ('v2.0')
    alone. Language-agnostic — a missing space after a comma is wrong in any language, so this
    runs even when word-split is off."""
    return _SPACE_AFTER_STOP.sub(r"\1 ", _SPACE_AFTER_COMMA.sub(r"\1 ", text))


# A whole alphabetic run: not the tail of an accented word, and not a URL or an
# address ('onlinelibrary.wiley.com'), whose parts are joined on purpose.
_ALPHA_RUN = re.compile(
    r"(?<![^\W\d_])(?<![A-Za-z][./@_])[A-Za-z]{4,}(?![^\W\d_])(?![./@_][A-Za-z])"
)
# Words that carry a sentence in English and are rare or absent in its neighbours.
_ENGLISH_MARKERS = frozenset(
    "the of and to is that for with are was were by which this from be been have has".split()
)
# Scans measured 0.18 to 0.32 in English, run-together lines included, and at most
# 0.003 in French, so the floor sits in an empty band.
_ENGLISH_SHARE = 0.05
_LANGUAGE_MIN_WORDS = 50

_FUNCTION_WORDS = frozenset(
    "a an and are as at be by can for from has have if in is it not of on or that the this "
    "to was we were which with".split()
)
# Words made of function words, and one abbreviation (`Theor. Chim. Acta`).
_CLOSED_COMPOUNDS = frozenset(
    "hereafter hereby herein nevertheless onto theor thereafter thereby therein thereof "
    "whereby wherein".split()
)
_COMBINING_FORMS = frozenset(
    "anti electro hydro hyper inter intra iso macro micro mono multi non ortho over poly post "
    "pre pseudo quasi semi spectro stereo sub super thermo trans ultra under".split()
)
_STANDALONE_WORD = re.compile(
    r"(?<![^\W\d_])(?<![-\u2010-\u2015])[A-Za-z]{4,}(?![^\W\d_])(?![-\u2010-\u2015])"
)
# Rank in wordninja's frequency list below which a piece counts as an everyday word.
_COMMON_RANK = 20_000


def reads_as_english(texts: list[str]) -> bool:
    """Whether scanned prose is English, from its function words. Too little text to
    judge counts as English, which is what the caller assumed before it could ask."""
    words = [w.casefold() for text in texts for w in re.findall(r"[^\W\d_]+", text)]
    if len(words) < _LANGUAGE_MIN_WORDS:
        return True
    return sum(w in _ENGLISH_MARKERS for w in words) / len(words) >= _ENGLISH_SHARE


def standalone_words(texts: list[str]) -> set[str]:
    """Words the document prints with a space on each side. A hyphenated part does not
    count: `trans-membrane` is no evidence that `trans` is a word here."""
    return {w.casefold() for text in texts for w in _STANDALONE_WORD.findall(text)}


@functools.cache
def _common_words() -> frozenset[str]:
    import wordninja

    ranked = wordninja.DEFAULT_LANGUAGE_MODEL._wordcost
    return frozenset(itertools.islice(ranked, _COMMON_RANK))


def _split_run(run: str, words: set[str]) -> str:
    """`run` with its dropped spaces restored, or unchanged without evidence for them.

    wordninja splits any alphabetic run, a real word it has not met included. Over 28
    scanned documents a guard on piece length alone made 2,110 splits and most were
    damage: `trans membrane`, `pseudo potentials`, `Cho thi a`. So a split needs its
    content words printed on their own elsewhere in this document, or, on a page too
    glued for that, function words between everyday ones. That leaves 178.
    """
    import wordninja

    pieces = wordninja.split(run)
    lowered = [p.casefold() for p in pieces]
    if len(pieces) < 2 or run.casefold() in _CLOSED_COMPOUNDS or "a" in (lowered[0], lowered[-1]):
        return run
    content = [p for p in lowered if p not in _FUNCTION_WORDS]
    if len(content) == len(lowered) and (lowered[0] in _COMBINING_FORMS or lowered[-1] == "less"):
        return run
    # `inhomogeneity` and `similarity` with one bad character: a short word on the
    # edge of one content word is an affix far more often than a dropped space.
    if len(lowered) == 2 and len(content) == 1 and lowered[0] in {
        "an", "as", "at", "be", "in", "is", "it", "on", "or"
    }:
        return run
    if lowered[-1] in {"an", "as", "at", "in", "it", "on", "or"} and lowered[-2] in content:
        return run
    if all(p in words for p in content):
        return " ".join(pieces)
    if len(pieces) >= 3 and len(content) < len(pieces) and all(
        len(p) >= 4 and p in _common_words() for p in content
    ):
        return " ".join(pieces)
    return run


def resegment_words(text: str, words: set[str] = frozenset()) -> str:
    """Re-insert the spaces RapidOCR drops inside a scanned line ('wherethefirst' ->
    'where the first'). `words` is what the document prints standing alone
    (`standalone_words`), and is the evidence a split is checked against. Only whole
    alphabetic runs are touched, so numbers and tokens like 'swim+8' survive. English
    only; the caller gates the language. Unchanged if wordninja isn't importable."""
    try:
        import wordninja  # noqa: F401
    except ImportError:
        return text
    return _ALPHA_RUN.sub(lambda match: _split_run(match.group(), words), text)
