"""Replay quote tails and table packing on the seven saved chemistry v2 bundles.

This is a fixed development probe. Header depths were labelled by inspection.
PDF text is a partial oracle, so only unique page hits are scored.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path

from pdf2md.cache import content_hash
from pdf2md.passage_split import split_passage_text
from pdf2md.passage_tokenizer import LexicalTokenizer
from pdf2md.reader import _reader_html
from pdf2md.schema import BlockType
from pdf2md.search import find_passages
from pdf2md.tables import html_header_depth

_HEADERS = {
    ("89528cca", "#/tables/0"): 2,
    ("05222881", "#/tables/1"): 4,
    ("05222881", "#/tables/2"): 2,
    ("e82a61c0", "#/tables/0"): 2,
    ("e82a61c0", "#/tables/3"): 2,
    ("bd620896", "#/tables/3"): 2,
}


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def _quotes(bundle: Path, passages: list[dict], source: Path) -> Counter:
    result = subprocess.run(
        ["pdftotext", "-layout", str(source), "-"], capture_output=True, check=True
    )
    pages = [_normalize(page) for page in result.stdout.decode().split("\f")]
    counts = Counter(passages=len(passages), poppler_warnings=int(bool(result.stderr)))
    for passage in passages:
        primary = [s["page"] for s in passage["sources"] if s["role"] == "primary"]
        if len(set(primary)) < 2:
            continue
        phrase = " ".join(passage["display_text"].split()[-6:])
        matches = find_passages(bundle, phrase, limit=len(passages))
        hit, = [m for m in matches if m.passage_id == passage["id"]]
        locations = [i for i, page in enumerate(pages, 1) if _normalize(phrase) in page]
        if len(locations) != 1:
            counts["inconclusive"] += 1
            continue
        counts["first_page_errors"] += int(primary[0] != locations[0])
        if hit.page != locations[0]:
            raise ValueError(f"expected {locations}, got {hit.pages} on {passage['id']}")
        counts[hit.location] += 1
    return counts


def _table(rows: list[list[str]], depth: int, markup: str, old: list[dict]) -> Counter:
    tokenizer = LexicalTokenizer()
    first = old[0]
    prefix = first["retrieval_text"].removesuffix(first["display_text"])
    caption = first["display_text"].partition("<table")[0]
    parts = split_passage_text(caption + markup, BlockType.TABLE,
                               lambda text: prefix + text, tokenizer, 512)
    assert depth == html_header_depth(markup)
    assert all(p.count("Columns:") == depth for p in parts)
    tokens = [tokenizer.count(prefix + part) for part in parts]
    assert max(tokens) <= 512
    # These six grids have no escaped delimiters or oversized cells.
    body = [line for part in parts for line in part.splitlines() if line.startswith("Row ")]
    assert len(body) == len(rows) - depth
    for index, line in enumerate(body, depth):
        key, data = line.split(": ", 1)
        assert key == f"Row {index}" and data.split(" | ") == rows[index]
    return Counter(html_tables=1, exact_rows=len(body), parts=len(parts), tokens=sum(tokens),
                   old_parts=len(old), old_tokens=sum(p["tokenizer"]["count"] for p in old))


def inspect_bundle(bundle: Path) -> Counter:
    source = bundle.parent / "source.pdf"
    manifest = json.loads((bundle / "manifest.json").read_text())
    doc_id = content_hash(source)
    assert doc_id == manifest["source"]["sha256"]
    with (bundle / "passages.jsonl").open() as stream:
        passages = [json.loads(line) for line in stream]
    counts = _quotes(bundle, passages, source)
    counts["documents"] += 1
    html = _reader_html(bundle.resolve(), manifest)
    tables = {t["block_id"]: t for t in json.loads((bundle / "provenance.json").read_text())["tables"]}
    for table in manifest["representations"]["tables"]:
        block = table["block_id"]
        if not table["json"]:
            continue
        artifact = json.loads((bundle / table["json"]).read_text())
        for item in manifest["review"]:
            if item["block_id"] != block or item["disposition"] != "action_required":
                continue
            crop = artifact.get("source_crop")
            if not item["asset"] and crop and (bundle / crop).is_file():
                assert f'href="{crop}"' in html
                counts["inspection_links_recovered"] += 1
        if depth := _HEADERS.get((doc_id[:8], block)):
            old = [p for p in passages if p["sources"][0]["block_id"] == block]
            counts.update(_table(artifact["rows"], depth, tables[block]["html"], old))
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    totals = Counter()
    for path in sorted(args.root.glob("*/v2/passages.jsonl")):
        totals.update(inspect_bundle(path.parent))
    if totals["documents"] != 7 or totals["html_tables"] != len(_HEADERS):
        parser.error("expected the seven chemistry v2 bundles and all six labelled tables")
    print(json.dumps(totals, indent=2, sort_keys=True))
