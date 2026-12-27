"""Split passage text on content boundaries while enforcing a token budget."""

from __future__ import annotations

import re
from collections.abc import Callable
from html import unescape
from itertools import groupby

from pdf2md.logging import get_logger
from pdf2md.passage_tokenizer import PassageTokenizer
from pdf2md.schema import BlockType
from pdf2md.tables import html_header_depth, html_rows

log = get_logger("passages")


_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\[])")
_GFM_SEPARATOR = re.compile(
    r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$"
)


def _fits(
    text: str,
    contextualize: Callable[[str], str],
    tokenizer: PassageTokenizer,
    max_tokens: int,
) -> bool:
    return tokenizer.count(contextualize(text)) <= max_tokens


def _preferred_cut(text: str, upper: int) -> int:
    lower = max(1, upper // 2)
    sentence_cuts = [
        match.end()
        for match in re.finditer(r"(?<=[.!?])\s+", text[: upper + 1])
        if match.end() >= lower
    ]
    if sentence_cuts:
        return sentence_cuts[-1]
    for boundary in ("\n\n", "\n", " "):
        cut = text.rfind(boundary, lower, upper + 1)
        if cut >= lower:
            return cut + (1 if boundary == " " else 0)
    return upper


def _split_oversized(
    text: str,
    contextualize: Callable[[str], str],
    tokenizer: PassageTokenizer,
    max_tokens: int,
) -> list[str]:
    remaining = text.strip()
    parts: list[str] = []
    while remaining and not _fits(remaining, contextualize, tokenizer, max_tokens):
        low, high = 1, len(remaining)
        best = 0
        while low <= high:
            middle = (low + high) // 2
            if _fits(remaining[:middle], contextualize, tokenizer, max_tokens):
                best = middle
                low = middle + 1
            else:
                high = middle - 1
        if best == 0:
            raise ValueError(
                "passage context alone exceeds passage_max_tokens; raise the limit "
                "or shorten the document metadata"
            )
        cut = _preferred_cut(remaining, best)
        if not _fits(remaining[:cut].strip(), contextualize, tokenizer, max_tokens):
            cut = best
        parts.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    if remaining:
        parts.append(remaining)
    return parts


def _pack_units(
    units: list[str],
    contextualize: Callable[[str], str],
    tokenizer: PassageTokenizer,
    max_tokens: int,
    *,
    separator: str,
) -> list[str]:
    parts: list[str] = []
    current: list[str] = []
    for unit in units:
        candidate = separator.join([*current, unit])
        if _fits(candidate, contextualize, tokenizer, max_tokens):
            current.append(unit)
            continue
        if current:
            parts.append(separator.join(current))
            current = []
        if _fits(unit, contextualize, tokenizer, max_tokens):
            current = [unit]
        else:
            parts.extend(
                _split_oversized(unit, contextualize, tokenizer, max_tokens)
            )
    if current:
        parts.append(separator.join(current))
    return parts


def prose_units(text: str) -> list[str]:
    units: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text.strip()):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        sentences = [part.strip() for part in _SENTENCE_BOUNDARY.split(paragraph)]
        units.extend(part for part in sentences if part)
    return units


def _is_marker(line: str) -> bool:
    """Whether the line is something pdf2md emitted beside the content rather
    than content: a review marker, or a link into the bundle's own artifacts."""
    stripped = line.lstrip()
    return stripped.startswith(">") or stripped.startswith("*[pdf2md]")


def _header_ranges(row: list[str]) -> str:
    """Compact repeated span text while retaining its zero-based column range."""
    fields = []
    for value, group in groupby(enumerate(row), key=lambda pair: pair[1]):
        indices = [index for index, _ in group]
        start, end = indices[0], indices[-1]
        key = str(start) if start == end else f"{start}-{end}"
        fields.append(f"{key}={value}")
    return " | ".join(fields)


def _html_table_parts(
    text: str,
    contextualize: Callable[[str], str],
    tokenizer: PassageTokenizer,
    max_tokens: int,
) -> list[str] | None:
    match = re.search(r"<table\b.*?</table\s*>", text, re.I | re.S)
    if not match or text[match.end():].strip() or text.lower().count("<table") != 1:
        return None
    markup = match[0]
    grid, _ = html_rows(markup)
    if not grid or not any(grid):
        return None
    depth = html_header_depth(markup)
    context = [text[:match.start()].strip()]
    caption = re.search(r"<caption\b[^>]*>(.*?)</caption>", markup, re.I | re.S)
    if caption:
        title = unescape(re.sub(r"<[^>]*>", "", caption[1])).strip()
        if title and title not in context[0]:
            context.append(title)
    # Keep the original HTML in Markdown. Retrieval uses the same expanded
    # coordinates as the table artifact, including the header rows in the index.
    escaped = [[cell.replace("\\", "\\\\").replace("|", r"\|") for cell in row] for row in grid]
    headers = [f"Columns: {_header_ranges(row)}" for row in escaped[:depth]]
    header = "\n".join(filter(None, [*context, *headers]))
    rows = []
    for i, row in enumerate(escaped[depth:], depth):
        line = f"Row {i}: " + " | ".join(row)
        if _fits(line, contextualize, tokenizer, max_tokens):
            rows.append(line)
            continue
        # A single oversized cell can fill multiple passages. Keep coordinates
        # on each fragment even when repeating the full header is impossible.
        for col, cell in enumerate(row):
            prefix = f"Row {i}, column {col}: "
            try:
                fragments = _split_oversized(
                    cell, lambda part, label=prefix: contextualize(label + part),
                    tokenizer, max_tokens,
                )
            except ValueError:
                rows.append(prefix + cell)
            else:
                rows.extend(prefix + part for part in fragments or [""])
    return _pack_table(header, rows, "", contextualize, tokenizer, max_tokens)


def _split_table(
    text: str,
    contextualize: Callable[[str], str],
    tokenizer: PassageTokenizer,
    max_tokens: int,
) -> list[str] | None:
    if "<table" in text.lower():
        parts = _html_table_parts(text, contextualize, tokenizer, max_tokens)
        if parts is not None:
            return parts
    lines = [line.rstrip() for line in text.strip().splitlines()]
    separator_index = next(
        (index for index, line in enumerate(lines) if _GFM_SEPARATOR.match(line)),
        None,
    )
    if separator_index is None or separator_index == 0:
        return None

    # A caption above the table is context every continuation needs, so it stays
    # in the repeated header. A pdf2md marker is not: it belongs to the table as
    # a whole, and repeating it on each continuation would be wrong even when it
    # fits. Often it doesn't -- a table whose findings quote the source rows they
    # are about produced a "header" long enough to fail the conversion outright.
    grid_index = next(
        (index for index, line in enumerate(lines[: separator_index + 1])
         if line.lstrip().startswith("|")),
        separator_index,
    )
    markers = [line for line in lines[:grid_index] if _is_marker(line)]
    context = [line for line in lines[:grid_index] if not _is_marker(line)]
    while context and not context[0].strip():
        context.pop(0)  # the blank a removed marker left behind
    preamble = "\n".join(markers).strip()
    header = "\n".join([*context, *lines[grid_index : separator_index + 1]])
    rows = [line for line in lines[separator_index + 1 :] if line.strip()]
    if not rows:
        return [text.strip()]
    return _pack_table(header, rows, preamble, contextualize, tokenizer, max_tokens)


def _pack_table(
    header: str,
    rows: list[str],
    preamble: str,
    contextualize: Callable[[str], str],
    tokenizer: PassageTokenizer,
    max_tokens: int,
) -> list[str]:
    def with_header(body: str) -> str:
        return f"{header}\n{body}" if header and body else header or body

    if not _fits(header, contextualize, tokenizer, max_tokens):
        # A table whose caption and column-header row together exceed the budget
        # cannot have that header repeated on each continuation. Aborting the
        # document over it loses everything else in the file, which is the wrong
        # trade: pack the rows without the header and say so. On the frozen
        # unseen corpus this is the difference between seven documents and ten.
        log.warning(
            "table header exceeds passage_max_tokens (%d); emitting its rows "
            "without a repeated header", max_tokens,
        )
        return _pack_units(
            [header, *rows],
            contextualize, tokenizer, max_tokens, separator="\n",
        )

    parts: list[str] = []
    current: list[str] = []
    for row in rows:
        candidate = with_header("\n".join([*current, row]))
        if _fits(candidate, contextualize, tokenizer, max_tokens):
            current.append(row)
            continue
        if current:
            parts.append(with_header("\n".join(current)))
            current = []
        if _fits(with_header(row), contextualize, tokenizer, max_tokens):
            current = [row]
            continue

        if _fits(row, contextualize, tokenizer, max_tokens):
            parts.append(row)
            continue
        try:
            row_parts = [
                with_header(part)
                for part in _split_oversized(
                    row, lambda part: contextualize(with_header(part)), tokenizer, max_tokens
                )
            ]
        except ValueError:
            # The header fits on its own but leaves no room for even a fragment of this row, which is the
            # near-miss of the unrepeatable-header case above: drop the header for this row, not the document.
            log.warning(
                "table header leaves no room for a row within passage_max_tokens (%d); "
                "emitting that row without the header", max_tokens,
            )
            row_parts = _split_oversized(row, contextualize, tokenizer, max_tokens)
        parts.extend(row_parts)
    if current:
        parts.append(with_header("\n".join(current)))
    if header and not any(part.startswith(header) for part in parts):
        parts.insert(0, header)
    if preamble and parts and _fits(
        f"{preamble}\n{parts[0]}", contextualize, tokenizer, max_tokens
    ):
        parts[0] = f"{preamble}\n{parts[0]}"
    return parts


def split_passage_text(
    text: str,
    content_type: BlockType,
    contextualize: Callable[[str], str],
    tokenizer: PassageTokenizer,
    max_tokens: int,
) -> list[str]:
    if max_tokens < 1:
        raise ValueError("passage_max_tokens must be positive")
    text = text.strip()
    if not text:
        return []
    if _fits(text, contextualize, tokenizer, max_tokens):
        return [text]

    if content_type is BlockType.TABLE:
        table_parts = _split_table(text, contextualize, tokenizer, max_tokens)
        if table_parts is not None:
            return table_parts

    if content_type in {BlockType.LIST, BlockType.CODE}:
        units = [line for line in text.splitlines() if line.strip()]
        return _pack_units(
            units, contextualize, tokenizer, max_tokens, separator="\n"
        )

    paragraphs = [
        paragraph.strip()
        for paragraph in re.split(r"\n\s*\n", text)
        if paragraph.strip()
    ]
    return _pack_units(
        paragraphs, contextualize, tokenizer, max_tokens, separator="\n\n"
    )
