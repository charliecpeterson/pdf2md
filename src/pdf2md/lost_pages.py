"""Pages the engine returned nothing for.

The accounting check covers the blocks an engine detected, so a page it lost whole is
outside it. A GPU that ran out of memory cost a 545-page book all but one block, and the
bundle said complete, nothing to review. Over 68 sound conversions (4,016 pages) no page
with content came back empty, so one that does was lost.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pypdfium2 as pdfium

from pdf2md.engines.base import EngineResult
from pdf2md.schema import Block, BlockType

# A notice such as "This page intentionally left blank" is not content.
_MIN_WORDS = 10
# Dark share of a scanned page. Text covers several percent; specks on a blank, far less.
_MIN_INK = 0.01


def mark_lost_pages(result: EngineResult, pdf_path: Path, engine_name: str) -> list[int]:
    """Add a block for every lost page, so each is emitted as a marker and reviewed.

    Raises when at least half the pages with content are gone: that is a failed run."""
    # A paragraph continued overleaf is one block, and can be all the next page holds.
    found = {span.page for block in result.blocks for span in block.source_regions()}
    lost: dict[int, str] = {}
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        for index in range(len(pdf)):
            if index + 1 not in found and (held := _content(pdf[index])):
                lost[index + 1] = held
    finally:
        pdf.close()
    if not lost:
        return []
    errors = page_errors(result)
    if len(lost) >= len(found):
        cause = next(iter(errors.values()), "no error reported")
        raise RuntimeError(
            f"{engine_name} returned nothing for {len(lost)} of {len(lost) + len(found)} "
            f"pages with content: {cause}"
        )
    for page, held in lost.items():
        cause = f": {errors[page]}" if page in errors else ""
        at = next((i for i, b in enumerate(result.blocks) if b.page > page), len(result.blocks))
        result.blocks.insert(at, Block(
            id=f"#/lost-pages/{page}", type=BlockType.OTHER, text="", page=page,
            engine=engine_name,
            extra={"lost_page": f"{engine_name} returned nothing for this page, which holds "
                                f"{held}{cause}"},
        ))
    return sorted(lost)


def page_errors(result: EngineResult) -> Mapping[int, str]:
    """What the engine said went wrong, by page. Keys are strings in a stored state."""
    return {int(page): str(message)
            for page, message in (result.quality_evidence.get("page_errors") or {}).items()}


def _content(page) -> str | None:
    words = len(page.get_textpage().get_text_bounded().split())
    if words >= _MIN_WORDS:
        return f"{words} words"
    image = page.render(scale=0.5, grayscale=True).to_pil()
    dark = sum(image.histogram()[:128]) / (image.width * image.height)
    return "a printed image" if dark >= _MIN_INK else None
