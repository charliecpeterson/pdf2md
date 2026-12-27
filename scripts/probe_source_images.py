"""Compare numbered text alone with one PDF region, using a local vision model.

Two different denominators: known regions (can the model read the image?) and
the previously retrieved excerpts (did a useful region reach it?).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from contextlib import closing
from pathlib import Path

import pypdfium2 as pdfium
from agent_benchmark import _passage_record
from probe_answer_support import trial
from probe_book_evidence import QUESTIONS, select

from pdf2md.cache import content_hash
from pdf2md.render import CropRenderer
from pdf2md.schema import BBox

MODEL = "qwen4:35b-a3b-nvfp4"
VISUAL = {
    "vector-line-value", "slater-planck-rho-subscript", "slater-volume-phase-space-shape",
    "attention-figure-two-panel-titles", "orbitals-equation-two-particle-coefficient",
    "dolg-figure-one-atoms", "dolg-figure-two-legend", "relqc-figure-1-1-panels",
    "atkins-co2-liquid-pressure", "atkins-clapeyron-equation",
}


def verify(root, path):
    results = QUESTIONS.parents[1] / "docs/results/answer-support-2026-12-26.json"
    pins = json.loads(results.read_text())["input_sha256"]
    if content_hash(path) != pins[str(path.relative_to(root))]:
        raise ValueError(f"input snapshot mismatch in {path}")


def documents(root):
    seen = set()
    for folder in ("books", "secondary"):
        for path in sorted((root / folder).glob("*/v1/passages.jsonl")):
            verify(root, path)
            with path.open() as stream:
                raw = list(map(json.loads, stream))
            doc_id, = {p["document"]["id"] for p in raw}
            if doc_id in seen:
                raise ValueError(f"duplicate document in {path}")
            seen.add(doc_id)
            records = {p["id"]: p for p in raw}
            if len(records) != len(raw):
                raise ValueError(f"duplicate passage in {path}")
            pdf = path.parents[1] / "source.pdf"
            if not pdf.exists() and folder == "books":
                pdf = root / "study" / path.parents[1].name / "source.pdf"
            if content_hash(pdf) != doc_id:
                raise ValueError(f"PDF hash mismatch in {path}")
            yield doc_id, pdf, records


def primary(record):
    return next(s for s in record["sources"] if s["role"] == "primary")


def region(records, page, block):
    hit, = [r for r in records.values() if r["split"]["index"] == 0
            and primary(r)["block_id"] == block and primary(r)["page"] == page]
    return hit


def first_image(selected):
    for index, passage in enumerate(selected, 1):
        if (passage["content_types"][0] in {"equation", "figure"}
                and primary(passage).get("bbox")
                and any(a["type"] in {"figure_image", "source_crop"} for a in passage["assets"])):
            return index
    return None


def render(pdf, source, path, band):
    page = source["page"]
    box = BBox(**source["bbox"])
    if band:
        with closing(pdfium.PdfDocument(str(pdf))) as document:
            left, _, right, _ = document[page - 1].get_bbox()
        box = BBox(left, box.y0, right, box.y1)
    with CropRenderer(pdf, dpi=220) as renderer:
        renderer.crop(page, box, path)
    return path.read_bytes()


def cases(root):
    components = json.loads(QUESTIONS.with_name("visual_component_questions.json").read_text())
    for q in components:
        q.update(pdf_pages=[q["page"]], evidence_block_ids=[q["block_id"]])
        yield q, q["kind"], None
    rankings = {}
    for name in ("visual.json", "atkins.json"):
        verify(root, root / name)
        rankings.update(json.loads((root / name).read_text())["pages"])
    for path in (QUESTIONS, QUESTIONS.with_name("agent_questions.json"),
                 QUESTIONS.with_name("equation_figure_agent_questions.json")):
        for q in json.loads(path.read_text())["questions"]:
            if q["id"] in VISUAL:
                yield q, "retrieved", rankings.get(q["id"])


def run(root, output):
    bank = list(cases(root))
    if len(bank) != 31 or len({q["id"] for q, _, _ in bank}) != len(bank):
        raise ValueError("expected 21 component and 10 retrieval questions")
    output.mkdir()
    completed = set()
    with (output / "results.jsonl").open("x") as stream:
        for doc_id, pdf, records in documents(root):
            for i, (q, group, ranking) in enumerate(bank):
                if doc_id != q.get("bundle_source_sha256", q["source_sha256"]):
                    continue
                if group != "retrieved":
                    hit = region(records, q["page"], q["block_id"])
                    if hit["content_types"][0] != group:
                        raise ValueError(f"wrong region kind for {q['id']}")
                    ids = [hit["id"]]
                    index = 1
                else:
                    candidates = list(map(_passage_record, records.values()))
                    mode = "mixed" if ranking else "top3"
                    _, _, ids = select(candidates, q["question"], mode, ranking)
                    index = first_image([records[k] for k in ids])
                pages = sorted({s["page"] for k in ids for s in records[k]["sources"]})
                modes = ["text", "box", "band"] if group == "equation" else ["text", "box"]
                shift = i % len(modes)
                for mode in modes[shift:] + modes[:shift]:
                    image = None
                    details = dict(group=group, arm=mode, source_sha256=doc_id)
                    if index is not None and mode != "text":
                        source = primary(records[ids[index - 1]])
                        path = output / f"{q['id']}-{mode}.png"
                        png = render(pdf, source, path, mode == "band")
                        image = (index, png)
                        details.update(image_excerpt=index, image_page=source["page"],
                                       image_sha256=hashlib.sha256(png).hexdigest())
                    row = trial(q, records, group, "index", MODEL, "", pages, ids, image=image)
                    print(json.dumps(row | details, ensure_ascii=False), file=stream, flush=True)
                    print(q["id"], mode, row.get("checked", False), row.get("failure", ""), flush=True)
                completed.add(q["id"])
    if len(completed) != len(bank):
        raise ValueError("missing source documents")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.root, args.output)
