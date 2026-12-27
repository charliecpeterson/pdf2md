"""Hold out caption links and compare retrieval on the original, unmasked data.

See docs/caption-retrieval.md. The control paper prints caption text without
the figures. A control passes when the ranker declines to force a visual.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from probe_book_evidence import QUESTIONS
from probe_linked_evidence import index_links, questions, score, selections, snapshots
from probe_reference_validation import protected

from pdf2md.engine_state import _block, _figure
from pdf2md.visual import recover_detached_captions


def masked_captions(doc):
    # Break the engine links in both directions. Preserve other figure
    # metadata, crop availability and the printed text of the caption blocks.
    blocks = [_block(b | {"extra": dict(b["extra"])}) for b in doc["blocks"]]
    figures = {f["block_id"]: _figure(f) for f in doc["figures"]}
    expected = {}
    for block in blocks:
        if owner := block.extra.pop("figure_caption_of", None):
            expected[block.id] = owner
            figures[owner].caption = None
            figures[owner].caption_bbox = None
    recover_detached_captions(blocks, list(figures.values()))
    return [
        dict(id=b.id, page=b.page, expected=expected.get(b.id),
             assigned=b.extra.get("figure_caption_of"))
        for b in blocks if b.id in expected or "figure_caption_of" in b.extra
    ]


def trial(query, passages, links, targets):
    arms = selections(query, passages, links)
    guarded, status = protected(query, arms, links[0])
    # Keep the visual and the best paragraph even when all three original
    # results were prose. An unresolved explicit reference still gets no boost.
    reserved = arms["lexical"] if status == "unresolved" else arms["preserve"]
    return dict(lexical=score(arms["lexical"], targets),
                preserve=score(arms["preserve"], targets),
                protected=score(guarded, targets), reserved=score(reserved, targets),
                status=status)


def evaluate(root, bank, pins):
    cases, audit, controls = {}, {}, {}
    for doc, passages, _, tasks in snapshots(root, bank, pins):
        links = index_links(doc, passages, reject_conflicts=True)
        paper = tasks[0]["paper"]
        for q in tasks:
            targets = pins["targets"][q["id"]]
            cases[q["id"]] = {
                style: trial(query, passages, links, targets) for style, query in questions(q)
            }
            _, query = next(questions(q | {"number": "999.999"}))
            controls[q["id"]] = trial(query, passages, links, [None, None])
        if paper == "2212.07334":
            for number in (1, 2):
                query = f"Find figure {number} and the discussion of droplet jumping."
                controls[f"absent-{number}"] = trial(query, passages, links, [None, None])
        audit[paper] = masked_captions(doc)
    return dict(cases=cases, audit=audit, controls=controls)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    bank = json.loads(QUESTIONS.with_name("caption_retrieval_questions.json").read_text())
    pins = json.loads(QUESTIONS.with_name("caption_retrieval_targets.json").read_text())
    rows = evaluate(args.root / "cuda/out", bank, pins)
    with args.output.open("x") as stream:
        json.dump(rows, stream, indent=2)
        stream.write("\n")
