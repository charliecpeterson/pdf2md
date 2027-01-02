"""Signs and Greek set in a Mathematical Pi font that carries no Unicode map.

AIP's papers of about 2000 draw `−`, `=`, parentheses and Greek from Pi fonts whose
PDFs say only which key was typed, so the text layer holds `2 0.14` for a printed
`-0.14` and `~6!` for `(6)`. PDFium names the font each character came from, which is
what makes this a decoding and not a guess: a `2` in MathematicalPi-One is a minus.

Each entry was checked against the rendered page. A code that was not seen is left as
it is, and a Pi font that renumbers its codes per file cannot be decoded this way.
"""

from __future__ import annotations

import ctypes

import pypdfium2.raw as pdfium_c

_DECODE = {
    "MathematicalPi-One": {"1": "+", "2": "-", "5": "=", "6": "±"},
    "MathematicalPi-Three": {"u": "|"},
    "Universal-GreekwithMathPi": {
        "~": "(", "!": ")", "@": "[", "#": "]", "F": "Φ", "S": "Σ", "d": "δ", "t": "τ",
    },
}
_CODES = frozenset(code for table in _DECODE.values() for code in table)


def decoded(textpage, index: int, char: str) -> str:
    """`char`, or the sign it stands for when a known Pi font drew it."""
    if char not in _CODES:
        return char
    name = ctypes.create_string_buffer(128)
    pdfium_c.FPDFText_GetFontInfo(textpage, index, name, len(name), ctypes.c_int())
    # A subset font is named `ABCDEF+MathematicalPi-One`.
    font = name.value.decode("utf-8", "replace").rpartition("+")[2]
    return _DECODE.get(font, {}).get(char, char)
