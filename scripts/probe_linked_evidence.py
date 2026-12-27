"""Measure retrieval of a figure or equation and its discussion as separate sources.

See docs/linked-evidence.md for the frozen prompts and selection rules. This
probe reads existing bundles, never a model or the original source PDFs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

from agent_benchmark import _passage_record, rank_chunks
from probe_answer_support import numbered
from probe_book_evidence import QUESTIONS, TOKENIZER

from pdf2md.cache import content_hash

NUMBER = r"\d+(?:[.-]\d+)*"
FIGURE = re.compile(rf"\bfig(?:ure)?\.?\s*({NUMBER})[a-z]?\b", re.I)
EQUATION = re.compile(rf"\beq(?:uation)?\.?\s*\(?\s*({NUMBER}[a-z]?)\b", re.I)
TAG = re.compile(rf"\\tag\s*{{\s*({NUMBER}[a-z]?)\s*}}", re.I)


def primary(passage):
    return next(s["block_id"] for s in passage["sources"] if s["role"] == "primary")


def index_links(doc, passages, *, reject_conflicts=False):
    """Only resolve a printed number if it names one object of its kind."""
    numbers = defaultdict(set)
    for fig in doc["figures"]:
        match = FIGURE.match((fig["caption"] or "").strip())
        if match:
            numbers["figure", match[1]].add(fig["block_id"])
    conflicts = set()
    for block in doc["blocks"]:
        if block["type"] == "equation":
            labels = TAG.findall(block["text"])
            if number := block["extra"].get("equation_number"):
                labels.append(str(number))
            if reject_conflicts and len({label.lower() for label in labels}) > 1:
                conflicts.add(block["id"])
            for label in labels:
                numbers["equation", label.lower()].add(block["id"])
    labels = {key: next(iter(ids)) for key, ids in numbers.items()
              if len(ids) == 1 and ids.isdisjoint(conflicts)}
    related = defaultdict(set)
    for passage in passages:
        kind = passage["content_types"][0]
        if kind in ("equation", "figure"):
            for s in passage["sources"]:
                if s["role"] == "context":
                    related[primary(passage)].add(s["block_id"])
        elif kind == "paragraph":
            for target, pattern in (("figure", FIGURE), ("equation", EQUATION)):
                for label in pattern.findall(passage["display_text"]):
                    if obj := labels.get((target, label.lower())):
                        related[obj].add(primary(passage))
    return labels, related


def link_digest(links):
    # Provenance also records run-specific paths and timings. Pin the inputs
    # to ranking instead, so moving the same bundle doesn't change the check.
    labels, related = links
    payload = [sorted(labels.items()), sorted((k, sorted(v)) for k, v in related.items())]
    return hashlib.sha256(json.dumps(payload).encode()).hexdigest()


def selections(question, passages, links):
    labels, related = links
    kind = re.search(r"\b(figure|equation)\b", question, re.I)[1].lower()
    match = (FIGURE if kind == "figure" else EQUATION).search(question)
    records = list(map(_passage_record, passages))
    by_id = {p["id"]: p for p in passages}
    ranked = [by_id[r["id"]] for r in rank_chunks(question, records, limit=len(records))]
    # All splits of one image compete as one destination for a reference.
    objects = {}
    for p in ranked + passages:
        if p["content_types"][0] == kind:
            objects.setdefault(primary(p), p)
    best = next((primary(p) for p in ranked if p["content_types"][0] == kind), None)
    named = labels.get((kind, match[1].lower())) if match else None
    direct = named if named in objects else best
    linked = direct
    if named not in objects:
        for p in ranked:
            if p["content_types"][0] == kind:
                break
            if p["content_types"][0] == "paragraph":
                targets = [obj for obj in objects if primary(p) in related.get(obj, ())]
                if len(targets) == 1:
                    linked, = targets
                    break
    prose = next((p for p in ranked if p["content_types"][0] == "paragraph"
                  and primary(p) in related.get(linked, ())), None)

    def top(*priority):
        selected = {}
        for p in [*priority, *ranked]:
            if p is not None:
                selected[p["id"]] = p
            if len(selected) == 3:
                break
        return list(selected.values())

    # Exploratory comparisons kept separate from the four planned strategies.
    strongest = next((p for p in ranked if p["content_types"][0] == "paragraph"), None)
    neighbors = []
    if direct in objects:
        index = passages.index(objects[direct])
        neighbors = [passages[i] for i in (index - 1, index + 1) if 0 <= i < len(passages)]
    return {"lexical": top(), "type": top(objects.get(best)), "number": top(objects.get(direct)),
            "linked": top(objects.get(linked), prose),
            "adjacent": top(objects.get(direct), *neighbors),
            "preserve": top(objects.get(linked), strongest, prose)}


def score(selected, targets):
    ids = [p["id"] for p in selected]
    visual, discussion = (key in ids for key in targets)
    return dict(ids=ids, lexical=TOKENIZER.count(numbered(selected)),
                visual=visual, discussion=discussion, both=visual and discussion)


def questions(task):
    for style in ("named", "topic"):
        number = " " + task["number"] if style == "named" else ""
        yield style, f"Find the {task['kind']}{number} and the discussion of {task['topic']}."


def snapshots(root, bank, pins):
    tasks = {t["id"]: t for t in bank}
    if len(tasks) != len(bank) or tasks.keys() != pins["targets"].keys():
        raise ValueError("missing or duplicate task")
    seen = set()
    for path in sorted(root.glob("*/v1/passages.jsonl")):
        doc = json.loads(path.with_name("provenance.json").read_text())
        key = doc["source_sha256"]
        if key not in pins["passages"]:
            continue
        if pins["passages"][key] != content_hash(path):
            raise ValueError(f"snapshot changed at {path}")
        with path.open() as stream:
            passages = list(map(json.loads, stream))
        lookup = {p["id"]: p for p in passages}
        if len(lookup) != len(passages) or {p["document"]["id"] for p in passages} != {key}:
            raise ValueError(f"inconsistent document at {path}")
        links = index_links(doc, passages)
        if link_digest(links) != pins["links"][key]:
            raise ValueError(f"reference links changed at {path}")
        subset = []
        for name, task in tasks.items():
            if task["source_sha256"] != key:
                continue
            if name in seen:
                raise ValueError(f"duplicate document for {name}")
            targets = pins["targets"][name]
            for target, page, kind in zip(targets, [task["visual_page"], task["discussion_page"]],
                                          [task["kind"], "paragraph"], strict=True):
                if target is None:
                    continue
                p = lookup[target]
                if p["content_types"][0] != kind or not any(
                    s["role"] == "primary" and s["page"] == page for s in p["sources"]
                ):
                    raise ValueError(f"incorrect target for {name}")
            seen.add(name)
            subset.append(task)
        if subset:
            yield doc, passages, links, subset
    if seen != tasks.keys():
        raise ValueError("incomplete corpus")


def evaluate(root, bank, pins):
    results = {}
    for _, passages, links, tasks in snapshots(root, bank, pins):
        for task in tasks:
            targets = pins["targets"][task["id"]]
            results[task["id"]] = {
                style: {arm: score(selected, targets)
                        for arm, selected in selections(query, passages, links).items()}
                for style, query in questions(task)
            }
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--targets", type=Path,
                        default=QUESTIONS.with_name("linked_evidence_targets.json"))
    args = parser.parse_args()
    bank = json.loads(QUESTIONS.with_name("linked_evidence_questions.json").read_text())
    pins = json.loads(args.targets.read_text())
    rows = evaluate(args.root, bank, pins)
    with args.output.open("x") as stream:
        json.dump(rows, stream, indent=2)
        stream.write("\n")
