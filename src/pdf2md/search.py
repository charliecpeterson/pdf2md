"""Search completed passage bundles while preserving source and review context.

The search is deliberately literal and offline. It reads the stable passage
interface instead of inventing a second corpus index or retrieval contract.
"""

from __future__ import annotations

import json
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path

from pypdfium2 import PdfiumError

from pdf2md.cache import (
    content_hash,
    doc_dir,
    document_dirs,
    is_document_dir,
    latest_version,
)
from pdf2md.logging import get_logger

log = get_logger("search")


@dataclass(frozen=True)
class SearchMatch:
    version_dir: Path
    run_fingerprint: str | None
    passage_id: str
    title: str
    page: int | None
    section: str
    authority: str
    review_dispositions: tuple[str, ...]
    excerpt: str
    source: str | None
    pages: tuple[int, ...]
    links: tuple[str, ...]
    location: str
    matched_roles: tuple[str, ...]
    matched_sources: list[dict]
    passage: dict
    findings: list[dict]
    neighbors: list[dict]


def compact_match(match: SearchMatch) -> dict:
    """What an agent needs to read, cite and check a hit, without the full record.

    The full form repeats the passage three ways (excerpt, display text, retrieval
    text) beside every region and finding. Twenty hits with one neighbor on a
    23-page paper were 140 KB that way and are 25 KB here."""
    record = {
        "passage_id": match.passage_id,
        "version_dir": str(match.version_dir),
        "title": match.title,
        "section": match.section,
        "pages": list(match.pages),
        "links": list(match.links),
        "location": match.location,
        "matched_roles": list(match.matched_roles),
        "authority": match.authority,
        "excerpt": match.excerpt,
    }
    if assets := [a["path"] for a in match.passage.get("assets") or [] if a.get("path")]:
        record["assets"] = assets
    if checks := [
        {"page": item["page"], "reason": item["reason"]}
        for item in match.findings if item["disposition"] == "action_required"
    ]:
        record["findings"] = checks
    if match.neighbors:
        record["neighbors"] = [
            {"passage_id": n["id"], "authority": n["authority"], "excerpt": n["display_text"]}
            for n in match.neighbors
        ]
    return record


def _latest_bundle(document: Path) -> Path:
    version = latest_version(document)
    if version is None:
        raise ValueError(f"no completed conversion found under {document}")
    bundle = document / f"v{version}"
    if not (bundle / "passages.jsonl").is_file():
        raise ValueError(f"completed bundle has no passages.jsonl: {bundle}")
    return bundle


def search_bundles(target: Path, *, output_root: Path | None = None) -> list[Path]:
    candidate = Path(target).expanduser().resolve()
    if candidate.is_file() and candidate.name == "passages.jsonl":
        return [candidate.parent]
    if candidate.is_file() and candidate.suffix.casefold() == ".pdf":
        document = doc_dir(
            content_hash(candidate),
            candidate,
            root=output_root,
        )
        return [_latest_bundle(document)]
    if candidate.is_dir() and (candidate / "provenance.json").is_file():
        if not (candidate / "passages.jsonl").is_file():
            raise ValueError(f"completed bundle has no passages.jsonl: {candidate}")
        return [candidate]
    if candidate.is_dir() and is_document_dir(candidate):
        return [_latest_bundle(candidate)]
    if candidate.is_dir():
        bundles = []
        for document in document_dirs(candidate, recursive=True):
            version = latest_version(document)
            if version is None:
                continue
            bundle = document / f"v{version}"
            if (bundle / "passages.jsonl").is_file():
                bundles.append(bundle)
        if bundles:
            return bundles
        raise ValueError(f"no completed bundles with passages.jsonl found under {candidate}")
    raise ValueError(
        "target must be a source PDF, document directory, completed bundle, "
        "passages.jsonl, or output library"
    )


def _normalized(text: str) -> str:
    return " ".join(text.split())


def _excerpt(text: str, query: str, *, max_chars: int = 360) -> str:
    normalized = _normalized(text)
    if len(normalized) <= max_chars:
        return normalized
    position = normalized.casefold().find(query.casefold())
    context = max(0, (max_chars - len(query)) // 2)
    start = max(0, position - context)
    end = min(len(normalized), start + max_chars)
    if end - start < max_chars:
        start = max(0, end - max_chars)
    if start:
        boundary = normalized.find(" ", start)
        start = boundary + 1 if boundary >= 0 else start
    if end < len(normalized):
        boundary = normalized.rfind(" ", start, end)
        end = boundary if boundary >= 0 else end
    excerpt = normalized[start:end].strip()
    return ("…" if start else "") + excerpt + ("…" if end < len(normalized) else "")


def _locate(
    sources: list[dict], needle: str, glyphs, *, case_sensitive: bool = False
) -> tuple[list[dict], str]:
    """Narrow a block citation only where every alternative could be checked."""
    from pdf2md.schema import BBox

    if glyphs is not None:
        found, spacing = [], []
        for source in sources:
            page = glyphs.page_chars(source["page"])
            box = source.get("bbox")
            if page is None or not box:
                return sources, "block"
            text = _normalized(page.text_lines(BBox(**box)))
            if not case_sensitive:
                text = text.casefold()
            if not text:
                return sources, "block"
            if needle in text:
                found.append(source)
            elif (" " in needle and any(c.isalpha() for c in needle)
                  and needle.replace(" ", "") in text.replace(" ", "")):
                spacing.append(source)
        if spacing:
            return found + spacing, "text_layer_spacing"
        if found:
            return found, "text_layer"
    return sources, "block"


def _source_link(version_dir: Path, source: dict) -> str:
    reference = source.get("source_page") or f"../source.pdf#page={source['page']}"
    relative, separator, fragment = reference.partition("#")
    resolved = (version_dir / relative).resolve()
    return str(resolved) + (f"#{fragment}" if separator else "")


def _load_passages(version_dir: Path) -> list[dict]:
    path = version_dir / "passages.jsonl"
    records = []
    for line_number, line in enumerate(path.read_text().split("\n"), start=1):
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSON in {path}:{line_number}: {exc.msg}") from exc
    return records


def find_passages(
    target: Path,
    query: str,
    *,
    output_root: Path | None = None,
    limit: int = 20,
    by_id: bool = False,
    neighbors: int = 0,
    quote: str | None = None,
) -> list[SearchMatch]:
    needle = _normalized(query)
    if not needle:
        raise ValueError("query must contain non-whitespace text")
    if limit < 1:
        raise ValueError("limit must be positive")

    if neighbors < 0:
        raise ValueError("neighbors must be nonnegative")
    if quote is not None:
        if not by_id:
            raise ValueError("--quote requires a passage ID and --id")
        needle = _normalized(quote)
        if not needle:
            raise ValueError("quote must contain non-whitespace text")
    else:
        needle = needle.casefold()
    bundles = search_bundles(target, output_root=output_root)
    if quote is not None and len(bundles) != 1:
        raise ValueError("scope --quote to one conversion to avoid passage ID collisions")
    matches = []
    for version_dir in bundles:
        passages = _load_passages(version_dir)
        items = None
        run_id = None
        pdf = version_dir.parent / "source.pdf"
        checked = False
        glyphs = None
        with ExitStack() as stack:
            for i, passage in enumerate(passages):
                text = passage.get("display_text") or ""
                if by_id:
                    if passage.get("id") != query:
                        continue
                    if quote is not None and needle not in _normalized(text):
                        continue
                elif needle not in _normalized(text).casefold():
                    continue
                if items is None:
                    review_path = version_dir / "review.json"
                    items = json.loads(review_path.read_text())["items"] if review_path.is_file() else []
                    manifest = version_dir / "manifest.json"
                    if manifest.is_file():
                        run_id = json.loads(manifest.read_text()).get("run_fingerprint")
                sources = passage.get("sources") or []
                if not any(s.get("role") == "primary" for s in sources):
                    raise ValueError(f"passage has no source: {passage.get('id', '<unknown>')}")
                document = passage.get("document") or {}
                selected, location = sources, "block"
                check_regions = quote is not None or (not by_id and len(sources) > 1)
                if check_regions and all(s.get("bbox") for s in sources):
                    if not checked:
                        from pdf2md.enrich import GlyphIndex

                        checked = True
                        try:
                            if pdf.is_file() and content_hash(pdf) == document.get("id"):
                                glyphs = stack.enter_context(GlyphIndex(pdf))
                        except (OSError, PdfiumError) as exc:
                            log.warning("using block citations for %s: %s", pdf, exc)
                    try:
                        selected, location = _locate(
                            sources, needle, glyphs, case_sensitive=quote is not None
                        )
                    except PdfiumError as exc:
                        log.warning("using block citation for %s: %s", passage["id"], exc)
                citations = {int(s["page"]): _source_link(version_dir, s) for s in selected}
                pages, links = tuple(citations), tuple(citations.values())
                breadcrumb = passage.get("section_breadcrumb") or []
                review = passage.get("review") or {}
                nearby = passages[max(0, i - neighbors):i] + passages[i + 1:i + 1 + neighbors]
                blocks = {s["block_id"] for p in [passage, *nearby] for s in p["sources"]}
                findings = [
                    item for item in items if item["block_id"] in blocks
                    or (item["page"] in pages and item["disposition"] == "action_required")
                ]
                matches.append(SearchMatch(
                    version_dir=version_dir,
                    run_fingerprint=run_id,
                    passage_id=str(passage.get("id") or ""),
                    title=str(document.get("title") or version_dir.parent.name),
                    page=pages[0] if len(pages) == 1 else None,
                    section=str(breadcrumb[-1].get("title") or "") if breadcrumb else "",
                    authority=str(passage.get("authority") or "unknown"),
                    review_dispositions=tuple(review.get("dispositions") or ()),
                    excerpt=text if by_id else _excerpt(text, needle),
                    source=links[0] if len(links) == 1 else None,
                    pages=pages,
                    links=links,
                    location=location,
                    matched_roles=tuple(dict.fromkeys(s["role"] for s in selected)),
                    matched_sources=selected,
                    passage=passage,
                    findings=findings,
                    neighbors=nearby,
                ))
                if len(matches) == limit:
                    return matches
    return matches
