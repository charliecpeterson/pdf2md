"""Replicate the paired retrieval study and check new section labels with Poppler.

Use the original converter snapshots. Only the candidate receives the dotted
numbers read back from the matching PDF. See docs/reference-validation.md.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from probe_book_evidence import QUESTIONS
from probe_linked_evidence import (
    EQUATION,
    FIGURE,
    index_links,
    primary,
    questions,
    score,
    selections,
    snapshots,
)

from pdf2md.cache import content_hash
from pdf2md.enrich import GlyphIndex, section_equation_number
from pdf2md.schema import BBox


def printed_labels(pdf, pattern=r"\((\d+\.\d+[a-z]?)\)"):
    """Independent nominal page coordinates for this unrotated, zero-origin set."""
    raw = subprocess.check_output(["pdftotext", "-bbox", str(pdf), "-"])
    xml = ET.fromstring(re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", b"", raw))
    for i, page in enumerate(xml.iterfind(".//{*}page"), 1):
        for word in page.iterfind(".//{*}word"):
            match = re.fullmatch(pattern, word.text or "")
            if match:
                x = (float(word.get("xMin")) + float(word.get("xMax"))) / 2
                y = float(page.get("height")) - (
                    float(word.get("yMin")) + float(word.get("yMax"))
                ) / 2
                yield i, match[1], x, y


def recover(doc, pdf):
    if content_hash(pdf) != doc["source_sha256"]:
        raise ValueError(f"wrong source PDF at {pdf}")
    printed = list(printed_labels(pdf))
    added = []
    with GlyphIndex(pdf) as glyphs:
        for b in doc["blocks"]:
            if b["type"] != "equation" or not b["bbox"] or b["extra"].get("equation_number"):
                continue
            pc = glyphs.page_chars(b["page"])
            if pc is None:
                continue
            box = BBox(**b["bbox"])
            number = section_equation_number(pc, box, pc.text_region(box), b["text"])
            if not number:
                continue
            b["extra"]["equation_number"] = number
            hits = [n for page, n, x, y in printed if page == b["page"]
                    and min(box.x0, box.x1) <= x <= max(box.x0, box.x1)
                    and min(box.y0, box.y1) <= y <= max(box.y0, box.y1)]
            added.append(dict(block=b["id"], page=b["page"], number=number, poppler=hits))
    return added


def protected(query, arms, labels):
    """Keep every baseline discussion, declining to promote an unresolved reference."""
    baseline = arms["lexical"]
    matches = [(kind, n.lower()) for kind, pattern in (("equation", EQUATION), ("figure", FIGURE))
               for n in pattern.findall(query)]
    if matches and (len(matches) != 1 or matches[0] not in labels):
        return baseline, "unresolved"
    candidate = arms["preserve"]
    if matches and primary(candidate[0]) != labels[matches[0]]:
        return baseline, "unresolved"
    paragraphs = [p for p in baseline if p["content_types"][0] == "paragraph"]
    if len(paragraphs) == 3:
        return baseline, "full"
    priority = [*candidate[:1], *paragraphs, *candidate[1:], *baseline]
    chosen = {p["id"]: p for p in priority}
    return list(chosen.values())[:3], "named" if matches else "topic"


def evaluate(root, bank, pins):
    cases, audit = {}, {}
    for doc, passages, old, tasks in snapshots(root / "cuda/out", bank, pins):
        key = doc["source_sha256"]
        audit[key] = recover(doc, root / "papers" / (tasks[0]["paper"] + ".pdf"))
        new = index_links(doc, passages, reject_conflicts=True)
        for q in tasks:
            name = q["id"]
            targets = pins["targets"][name]
            cases[name] = {}
            for style, query in questions(q):
                before = selections(query, passages, old)
                after = selections(query, passages, new)
                chosen, status = protected(query, after, new[0])
                cases[name][style] = dict(
                    lexical=score(before["lexical"], targets),
                    preserve=score(before["preserve"], targets),
                    recovered=score(after["preserve"], targets),
                    protected=score(chosen, targets), status=status,
                )
            _, control = next(questions(q | {"number": "999.999"}))
            arms = selections(control, passages, new)
            chosen, status = protected(control, arms, new[0])
            cases[name]["declined_unknown"] = status == "unresolved" and chosen == arms["lexical"]
    return dict(cases=cases, audit=audit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    bank = json.loads(QUESTIONS.with_name("reference_validation_questions.json").read_text())
    pins = json.loads(QUESTIONS.with_name("reference_validation_targets.json").read_text())
    rows = evaluate(args.root, bank, pins)
    with args.output.open("x") as stream:
        json.dump(rows, stream, indent=2)
        stream.write("\n")
