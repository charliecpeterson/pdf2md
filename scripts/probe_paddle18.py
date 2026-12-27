"""Read existing Docling crops with PaddleOCR-VL-1.8. Run in a separate CUDA env.

Use project Python for 'score', which reuses the frozen row alignment and labels.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from time import perf_counter

MODEL = "PaddlePaddle/PaddleOCR-VL-1.8"
REVISION = "7ce6ff8e4aac449e61f6086641912161b09216ae"
PAGES = (1, 6, 7, 12)


def crop_paths(crops, cells):
    if cells:
        run = json.loads((crops / "paddle-run.json").read_text())
        for i, entry in enumerate(run["results"]):
            path = crops / entry["path"]
            if hashlib.sha256(path.read_bytes()).hexdigest() != entry["input_sha256"]:
                raise ValueError(f"crop changed: {path.name}")
            yield i, path
    else:
        for page in PAGES:
            path, = crops.glob(f"tables_*_p{page}.png")
            yield page, path


def read(crops: Path, output: Path, cells: bool):
    import torch
    from PIL import Image
    from transformers import AutoModelForImageTextToText, AutoProcessor

    output.mkdir(exist_ok=False)
    model = AutoModelForImageTextToText.from_pretrained(
        MODEL, revision=REVISION, dtype=torch.bfloat16,
    ).to("cuda").eval()
    processor = AutoProcessor.from_pretrained(MODEL, revision=REVISION)
    records = []
    for page, path in crop_paths(crops, cells):
        with Image.open(path) as source:
            image = source.convert("RGB")
        start = perf_counter()
        messages = [{"role": "user", "content": [
            {"type": "image", "image": image},
            {"type": "text", "text": "OCR:" if cells else "Table Recognition:"},
        ]}]
        inputs = processor.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=True, return_dict=True,
            return_tensors="pt", processor_kwargs={"images_kwargs": {"size": {
                "shortest_edge": processor.image_processor.size["shortest_edge"],
                "longest_edge": 1280 * 28 * 28,
            }}},
        ).to(model.device)
        with torch.inference_mode():
            result = model.generate(**inputs, max_new_tokens=64 if cells else 4096, do_sample=False)
        ids = result[0, inputs["input_ids"].shape[-1]:].tolist()
        ended = ids[-1:] == [processor.tokenizer.eos_token_id]
        text = processor.decode(ids[:-1] if ended else ids)
        (output / f"{page}.txt").write_text(text)
        records.append(dict(index=page, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                            tokens=len(ids), ended=ended))
        print(page, len(ids), ended, round(perf_counter() - start, 2), text[:60], flush=True)
    (output / "index.json").write_text(json.dumps(records))


def table_grid(text):
    from pdf2md.tables import html_rows

    if "<table" in text:
        return html_rows(text)[0]
    if "<fcel>" not in text:
        raise ValueError("unrecognized table markup")
    # Data rows in this fixture have no spans. Never shift a value into
    # an empty column or infer the contents of a merged cell.
    grid = []
    for line in text.split("<nl>"):
        if re.search(r"<(?:lcel|ucel|xcel)>", line):
            continue
        grid.append([v.strip() for v in re.split(r"<(?:fcel|ecel)>", line)[1:]])
    return grid


def score(output: Path):
    from eval_scan_degradation import _GROUND_TRUTH, score_table_rows

    truth = json.loads(_GROUND_TRUTH.read_text())
    index = json.loads((output / "index.json").read_text())
    if [entry["index"] for entry in index if entry["ended"]] != list(PAGES):
        raise ValueError("missing or truncated table reads")
    reports = {}
    for page in PAGES:
        grid = table_grid((output / f"{page}.txt").read_text())
        rows = [("table", i, row) for i, row in enumerate(grid)]
        reports[page] = score_table_rows(rows, truth)
        print(page, reports[page]["counts"])
    (output / "scores.json").write_text(json.dumps(reports, indent=2))


def score_cells(output: Path, crops: Path):
    import eval_numeric_tables as numeric

    labels = json.loads(numeric._LABELS.read_text())
    archive, _, run = numeric._paddle_cell_reference(labels, crops / "paddle-run.json")
    expected = {
        (doc["source_sha256"], cell["block_id"], cell["row"], cell["column"]): cell["expected"]
        for doc in labels["documents"] for cell in doc["cells"]
    }
    index = json.loads((output / "index.json").read_text())
    current = {}
    for i, (record, entry) in enumerate(zip(index, run["results"], strict=True)):
        key = (entry["source_sha256"], entry["block_id"], entry["source_row"], entry["source_column"])
        if key in current or key not in expected or record["index"] != i:
            raise ValueError(f"unexpected cell at index {i}")
        if record["sha256"] != entry["input_sha256"] or not record["ended"]:
            raise ValueError(f"mismatched input or truncated read at index {i}")
        values = numeric._NUMERIC_TOKEN.findall((output / f"{i}.txt").read_text())
        current[key] = values[0] if len(values) == 1 else None

    def outcome(actual, gold):
        if actual is None:
            return "tool_refused"
        return "agree" if numeric._values_equal(actual, gold) else "disagree"

    transitions = Counter()
    for key, gold in expected.items():
        before = outcome(archive.get(key), gold)
        after = outcome(current.get(key), gold)
        transitions[f"{before} -> {after}"] += 1
    return {"labels": len(expected), "crops": len(current), "transitions": dict(transitions)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["read", "cells", "score", "score-cells"])
    parser.add_argument("output", type=Path)
    parser.add_argument("--crops", type=Path)
    args = parser.parse_args()
    if args.action != "score" and not args.crops:
        parser.error(f"{args.action} requires --crops")
    if args.action in ("read", "cells"):
        read(args.crops, args.output, args.action == "cells")
    elif args.action == "score-cells":
        print(json.dumps(score_cells(args.output, args.crops)))
    else:
        score(args.output)
