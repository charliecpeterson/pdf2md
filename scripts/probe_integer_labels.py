"""Replay frozen Docling states and check unique integer destinations against Poppler.

See docs/integer-equation-labels.md. A paper's printed inventory fixes the
denominator. An unreadable or ambiguous target stays in the missed count.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from probe_linked_evidence import index_links
from probe_reference_validation import printed_labels

from pdf2md.cache import content_hash
from pdf2md.config import Config
from pdf2md.engine_state import StoredEngine
from pdf2md.pipeline import convert_file


def destinations(doc):
    labels, _ = index_links(doc, [], reject_conflicts=True)
    return {n: block for (kind, n), block in labels.items() if kind == "equation"}


def compare(before, after, pages, printed):
    expected = {str(n): int(page) for page, numbers in pages.items() for n in numbers}
    if len(expected) != sum(map(len, pages.values())):
        raise ValueError("this probe needs unique printed numbers")
    blocks = {b["id"]: b for b in before["blocks"] if b["type"] == "equation"}
    positions = {n: set() for n in expected}
    for page, number, x, y in printed:
        if expected.get(number) != page:
            continue
        for block, b in blocks.items():
            box = b["bbox"]
            if not box or b["page"] != page:
                continue
            if (min(box["x0"], box["x1"]) <= x <= max(box["x0"], box["x1"])
                    and min(box["y0"], box["y1"]) <= y <= max(box["y0"], box["y1"])):
                positions[number].add(block)
    old, new = destinations(before), destinations(after)
    return {
        n: dict(page=expected.get(n), poppler=sorted(positions.get(n, ())),
                before=old.get(n), after=new.get(n))
        for n in dict.fromkeys([*expected, *old, *new])
    }


def evaluate(root, replay, bank):
    versions = {}
    for path in (root / "out").glob("*/v1/provenance.json"):
        key = json.loads(path.read_text())["source_sha256"]
        if key in versions:
            raise ValueError(f"duplicate baseline for {key}")
        versions[key] = path
    results = {}
    for paper, pin in bank.items():
        pdf = root / "papers" / f"{paper}.pdf"
        if content_hash(pdf) != pin["sha256"]:
            raise ValueError(f"source changed for {paper}")
        path = versions[pin["sha256"]]
        before = json.loads(path.read_text())
        run = convert_file(pdf, engine=StoredEngine(path.parent, ()), output_root=replay,
                           config=Config(digitize_figures=False, ocr_figures=False))
        after = json.loads((run.out_dir / "provenance.json").read_text())
        if not run.coverage.accounted_for or run.coverage.dropped:
            raise ValueError(f"incomplete replay for {paper}")
        changes = []
        for a, b in zip(before["blocks"], after["blocks"], strict=True):
            if any(a[k] != b[k] for k in ("id", "type", "page", "bbox", "text")):
                raise ValueError(f"parser or block content changed for {paper}")
            old = a["extra"].get("equation_number")
            new = b["extra"].get("equation_number")
            if old != new:
                changes.append(dict(block=b["id"], page=b["page"], before=old, after=new))
        printed = printed_labels(pdf, r"\((\d+[a-z]?)\)")
        results[paper] = dict(
            blocks=len(after["blocks"]), pages=after["page_count"], changes=changes,
            coverage_equal=before["coverage"] == after["coverage"],
            passages_equal=content_hash(path.with_name("passages.jsonl"))
            == content_hash(run.out_dir / "passages.jsonl"),
            labels=compare(before, after, pin["pages"], printed),
        )
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    bank = Path(__file__).resolve().parents[1] / "tests/integer_equation_labels.json"
    args.destination.mkdir()
    results = evaluate(args.root, args.destination / "out", json.loads(bank.read_text()))
    (args.destination / "results.json").write_text(json.dumps(results, indent=2) + "\n")
