"""Test answer and citation support on the saved development books and papers.

See docs/answer-support.md for the input layout. Raw replies stay in scratch.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

from agent_benchmark import _passage_record, score_answer
from probe_book_evidence import BUDGET, MODEL, QUESTIONS, TOKENIZER, ask, select


def support(passages, page, quote):
    """A copied span locates a passage. It does not prove entailment."""
    needle = " ".join(quote.split())
    if len(needle.split()) < 3:
        return "too_short", None
    hits = [p for p in passages if needle in " ".join(p["display_text"].split())]
    if len(hits) != 1:
        return "ambiguous" if hits else "not_found", None
    passage, = hits
    pages = {s["page"] for s in passage["sources"]}
    if page not in pages:
        return "wrong_page", None
    if len(pages) != 1:
        return "multiple_pages", None
    return "located", passage


def primary_hit(passages, question, page=None):
    if "evidence_block_ids" not in question:
        return None
    return any(
        s["role"] == "primary" and s["block_id"] in question["evidence_block_ids"]
        and s["page"] in question["pdf_pages"] and (page is None or page == s["page"])
        for p in passages for s in p["sources"]
    )


def grade(question, passages, reply, style):
    answer, page = reply["answer"], reply["page"]
    correct = score_answer(answer, question["answer"])
    refusal = question["answer"]["kind"] == "refusal"
    pages = {s["page"] for p in passages for s in p["sources"]}
    cited = page in question["pdf_pages"] and page in pages
    joint = correct and (page == 0 if refusal else cited)
    metrics = dict(cited=cited, correct=correct, joint=joint)
    if style == "plain":
        return metrics
    located = None
    if style == "quote":
        status, located = support(passages, page, reply["quote"])
        if page == 0 and not reply["quote"]:
            status = "abstained"
    else:
        index = reply["excerpt"]
        if page == 0 and index == 0:
            status = "abstained"
        elif not 1 <= index <= len(passages):
            status = "invalid_index"
        elif not any(s["page"] == page and s["role"] == "primary"
                     for s in passages[index - 1]["sources"]):
            status = "wrong_page"
        else:
            status = "located"
            located = passages[index - 1]
    supported = status == "abstained" if refusal else (
        located is not None and primary_hit([located], question, page) is not False
    )
    metrics.update(citation_status=status, located_id=located["id"] if located else None,
                   located_authority=located["authority"] if located else None,
                   checked=joint and supported)
    return metrics


def numbered(selected):
    pieces = []
    for i, p in enumerate(selected, start=1):
        record = _passage_record(p)
        pieces.append(f"Excerpt {i} · PDF pages {record['pages']}\n{record['text']}")
    evidence = "\n\n".join(pieces)
    if TOKENIZER.count(evidence) > BUDGET:
        raise ValueError("excerpt numbering exceeds evidence budget")
    return evidence


def validate_reply(reply, style):
    if (type(reply["page"]) is not int or not isinstance(reply["answer"], str)
            or (style == "quote" and not isinstance(reply["quote"], str))
            or (style == "index" and type(reply["excerpt"]) is not int)):
        raise ValueError("invalid reply fields")


def trial(q, passages, mode, style, model, evidence, pages, ids, *, image=None):
    selected = [passages[i] for i in ids]
    if style == "index":
        evidence = numbered(selected)
    row = dict(id=q["id"], mode=mode, style=style, model=model, ids=ids, pages=pages,
               lexical=TOKENIZER.count(evidence), primary=primary_hit(selected, q),
               hit=bool(set(pages).intersection(q["pdf_pages"])), joint=False, correct=False,
               cited=False)
    start = time.monotonic()
    try:
        result = ask(q["question"], evidence, style=style, model=model, image=image)
        row.update(prompt_tokens=result["prompt_eval_count"], output_tokens=result["eval_count"],
                   reason=result.get("done_reason"), content=result["message"]["content"])
        if row["reason"] != "stop":
            raise ValueError("incomplete generation")
        reply = json.loads(row["content"])
        validate_reply(reply, style)
        row.update(grade(q, selected, reply, style))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        row["failure"] = str(exc)
    row["seconds"] = round(time.monotonic() - start, 3)
    return row


def conditions(i, visual, comparison):
    larger = "qwen4:35b-a3b-nvfp4"
    if comparison == "citations":
        styles = ["quote", "index"] if i % 2 else ["index", "quote"]
        yield "mixed" if visual else "top3", [(larger, style) for style in styles]
        return
    numbered = comparison == "numbered"
    if numbered:
        modes = ["mixed" if visual else "top3"]
    else:
        modes = ["top3", "pairs", "mixed"] if visual else ["top3", "pairs"]
    models = [MODEL, larger] if numbered else [MODEL]
    if i % 2:
        models.reverse()
    offset = i % len(modes)
    for j, mode in enumerate(modes[offset:] + modes[:offset]):
        styles = ["plain", "index" if numbered else "quote"]
        if (i + j) % 2:
            styles.reverse()
        yield mode, [(model, style) for model in models for style in styles]


def run(root, output, comparison):
    books = json.loads(QUESTIONS.read_text())["questions"]
    questions = list(books)
    files = {}
    for folder in ("books", "secondary"):
        for path in (root / folder).glob("*/v1/passages.jsonl"):
            with path.open() as stream:
                key = json.loads(next(stream))["document"]["id"]
            if key in files:
                raise ValueError(f"duplicate document {key}")
            files[key] = path
    for name in ("agent_questions", "equation_figure_agent_questions"):
        bank = json.loads(QUESTIONS.with_name(f"{name}.json").read_text())["questions"]
        questions.extend(q for q in bank if q["bundle_source_sha256"] in files
                         and q["id"] != "attention-equation-denominator")
    rankings = {}
    for name in ("visual", "atkins"):
        data = json.loads((root / f"{name}.json").read_text())
        source = data["source"]
        ids = {q["id"] for q in books if q["bundle_source_sha256"] == source["sha256"]}
        if not ids or ids != data["pages"].keys():
            raise ValueError("unexpected visual ranking source or question IDs")
        if any(sorted(pages) != list(range(1, source["count"] + 1))
               for pages in data["pages"].values()):
            raise ValueError("incomplete visual page ranking")
        rankings[source["sha256"]] = data["pages"]
    if set(rankings) != {q["bundle_source_sha256"] for q in books} or not rankings.keys() <= files.keys():
        raise ValueError("expected rankings and passages for both books")
    if len(books) != 14 or len(questions) != 22:
        raise ValueError("expected 14 book and 8 additional questions")
    with output.open("x") as stream:
        for key, path in files.items():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            with path.open() as lines:
                raw = list(map(json.loads, lines))
            passages = {p["id"]: p for p in raw}
            if len(raw) != len(passages) or {p["document"]["id"] for p in raw} != {key}:
                raise ValueError(f"ambiguous passages in {path}")
            records = list(map(_passage_record, raw))
            for i, q in enumerate(questions):
                if q["bundle_source_sha256"] != key:
                    continue
                visual = rankings[key][q["id"]] if key in rankings else None
                for mode, pairs in conditions(i, visual, comparison):
                    selection = select(records, q["question"], mode, visual)
                    for model, style in pairs:
                        row = trial(q, passages, mode, style, model, *selection)
                        row.update(passage_sha256=digest, cohort="books" if visual else "secondary")
                        print(json.dumps(row, ensure_ascii=False), file=stream, flush=True)
                        print(q["id"], model, mode, style, row["joint"],
                              row.get("failure", ""), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    comparison = parser.add_mutually_exclusive_group()
    comparison.add_argument("--numbered", dest="comparison", action="store_const", const="numbered",
                            help="Compare numbered citations on two models")
    comparison.add_argument("--citations", dest="comparison", action="store_const", const="citations",
                            help="Compare copied quotes and numbered excerpts on Qwen4")
    args = parser.parse_args()
    run(args.root, args.output, args.comparison)
