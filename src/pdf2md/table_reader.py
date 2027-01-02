"""A second reading of a scanned table's image, from a server running PaddleOCR-VL.

Measured on 26 scanned tables MinerU had read (4,032 numeric cells), it disagreed on 83
cells and could not place 71; Tesseract disagreed on 769 and could not place 1,355. It
gave the printed value for all 7 known MinerU digit errors, Tesseract for 2. Of its 77
disagreements in the six dense grids, the page sided with it on 69 and with MinerU on 3.

The reading flags a cell for review and never replaces the engine's value.
"""

from __future__ import annotations

import base64
import json
import re
import urllib.request
from pathlib import Path

from pdf2md.logging import get_logger
from pdf2md.render import png_bytes
from pdf2md.table_verify import typed_value
from pdf2md.tables import html_rows

log = get_logger("table_reader")

_PROMPT = "Table Recognition:"  # the model card's task prompt
_MAX_TOKENS = 12000  # a 50-row, 16-column grid took 4,400
_TIMEOUT = 300.0
# PaddleOCR-VL's own table markup: one tag opens each cell, `<nl>` ends a row. The last
# three continue a merged cell and carry no text of their own.
_CELL = re.compile(r"<(?:fcel|ecel|lcel|ucel|xcel)>")

Cells = dict[tuple[int, int], str]


class TableReader:
    """Reads table crops through an OpenAI-compatible endpoint serving one model."""

    def __init__(self, base_url: str) -> None:
        self._url = base_url.rstrip("/")
        # The run checked the server before the parse. If it has gone since, every table is
        # refused below: the parse is finished by now and is not worth losing over this.
        try:
            self.name = served_model(self._url)
        except (OSError, ValueError, LookupError):
            self.name = "unavailable"

    def read(self, rows: list[list[str]], crop: Path) -> tuple[Cells | None, str | None]:
        """The crop's reading at the engine's cell positions, or why there is none."""
        image = base64.b64encode(png_bytes(crop)).decode()
        try:
            reply = _request(f"{self._url}/chat/completions", {
                "model": self.name,
                "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image}"}},
                    {"type": "text", "text": _PROMPT},
                ]}],
                "temperature": 0,
                "max_tokens": _MAX_TOKENS,
                "skip_special_tokens": False,  # the cell tags are special tokens
            })
            choice = reply["choices"][0]
        except (OSError, ValueError, LookupError) as exc:
            log.warning("no second reading of %s: %s", crop.name, exc)
            return None, "reader_unavailable"
        if choice.get("finish_reason") != "stop":
            return None, "reading_truncated"
        cells = place_reading(rows, parse_reading(choice["message"]["content"] or ""))
        return (cells, None) if cells else (None, "grid_alignment_failed")


def served_model(base_url: str, timeout: float = 10.0) -> str:
    """The name of the model the endpoint serves. Raises OSError when it cannot be reached."""
    return str(_request(f"{base_url.rstrip('/')}/models", timeout=timeout)["data"][0]["id"])


def _request(url: str, payload: dict | None = None, timeout: float = _TIMEOUT) -> dict:
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode() if payload else None,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


def parse_reading(text: str) -> list[list[str]]:
    """The reply as rows of cell text, from either markup the model writes."""
    if "<table" in text:
        return html_rows(text)[0]
    rows = (
        [re.sub(r"<\|?/?\w+\|?>", "", cell).strip() for cell in _CELL.split(line)[1:]]
        for line in text.split("<nl>")
    )
    return [row for row in rows if row]


def _key(cell: str) -> str:
    """What makes two readings of one cell the same, whatever their typography."""
    number = typed_value(cell.replace("$", ""))[1]
    return number or re.sub(r"\W+", "", cell).lower()


def place_reading(rows: list[list[str]], reading: list[list[str]]) -> Cells:
    """The reading's value for each engine cell whose row can be told apart.

    A row is found by the *other* cells in it, never by the cell in question, so a
    disagreement cannot hide itself by moving the match. At least half of them have to
    agree, and a tie between two rows places nothing."""
    wanted = [[_key(cell) for cell in row] for row in rows]
    found = [[_key(cell) for cell in row] for row in reading]
    cells: Cells = {}
    for r, row in enumerate(wanted):
        same = [[c < len(other) and bool(key) and other[c] == key for c, key in enumerate(row)]
                for other in found]
        totals = [sum(matches) for matches in same]
        filled = sum(bool(key) for key in row)
        for c, key in enumerate(row):
            if not key or not found:
                continue
            others = filled - 1
            scores = [total - matches[c] for total, matches in zip(totals, same)]
            best = max(scores)
            if best == 0 or best * 2 < others or scores.count(best) > 1:
                continue
            match = reading[scores.index(best)]
            if c < len(match) and match[c]:
                cells[r, c] = match[c]
    return cells
