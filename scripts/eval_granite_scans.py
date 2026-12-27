"""Probe a local Granite-Docling MLX snapshot on the controlled Dolg scan fixture.

Run with project Python, --python pointing to a separate mlx-vlm environment.
Keep the page images, raw DocTags and exact per-cell outcomes outside the repo.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

PROMPT = "Convert this page to docling."


def read_images(snapshot: Path, output: Path) -> None:
    from mlx_vlm import generate, load
    from mlx_vlm.prompt_utils import apply_chat_template
    from mlx_vlm.utils import load_config

    model, processor = load(str(snapshot))
    prompt = apply_chat_template(processor, load_config(str(snapshot)), PROMPT, num_images=1)
    for image in sorted(output.glob("*.png")):
        result = generate(
            model, processor, prompt, [str(image)], max_tokens=4096, temperature=0.0
        )
        image.with_suffix(".doctags").write_text(result.text)


def score(image: Path, truth: dict) -> dict:
    from docling_core.types.doc.document import DoclingDocument, DocTagsDocument
    from eval_scan_degradation import _counts, _outcome, _source_row
    from PIL import Image

    tags = image.with_suffix(".doctags").read_text()
    with Image.open(image) as raster:
        parsed = DocTagsDocument.from_doctags_and_image_pairs([tags], [raster])
        doc = DoclingDocument.load_from_doctags(parsed, document_name=image.stem)
    rows = [
        (table.self_ref, i, [cell.text for cell in row])
        for table in doc.tables for i, row in enumerate(table.data.grid)
    ]
    cells = []
    for row in truth["rows"]:
        aligned = _source_row(rows, row["key"], len(truth["columns"]))
        for i, expected in enumerate(row["values"]):
            actual = aligned[3][i] if aligned else None
            outcome, _ = _outcome(actual, expected)
            cells.append(dict(row=row["key"], column=truth["columns"][i],
                              expected=expected, actual=actual, outcome=outcome))
    return {"tables": len(doc.tables), "counts": _counts(cells, "outcome"), "cells": cells}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--python", type=Path, required=True)
    args = parser.parse_args()

    import pypdfium2 as pdfium
    from eval_scan_degradation import _GROUND_TRUTH, _sha256

    from pdf2md.scan_deskew import deskew_scanned_pdf

    source = _GROUND_TRUTH.parent / "fixtures/degradation/dolg-table-iii-scan-degradation.pdf"
    manifest = json.loads(source.with_suffix(".manifest.json").read_text())
    truth = json.loads(_GROUND_TRUTH.read_text())
    if (_sha256(source) != manifest["corpus_sha256"]
            or truth["source_sha256"] != manifest["source_sha256"]):
        raise ValueError("fixture or source identity changed")
    args.output.mkdir(parents=True, exist_ok=False)
    with deskew_scanned_pdf(source) as prepared:
        for path, pages, prefix in [(source, [1, 6, 7, 12], "raw"), (prepared.path, [7], "deskew")]:
            pdf = pdfium.PdfDocument(str(path))
            try:
                for page in pages:
                    pdf[page - 1].render(scale=300 / 72).to_pil().save(
                        args.output / f"{prefix}-{page}.png"
                    )
            finally:
                pdf.close()
    subprocess.run(
        [args.python, __file__, "--worker", args.snapshot, args.output],
        env={**os.environ, "HF_HUB_OFFLINE": "1"}, check=True,
    )
    results = {}
    for image in sorted(args.output.glob("*.png")):
        result = score(image, truth)
        results[image.stem] = result
        print(image.stem, result["counts"])
    (args.output / "scores.json").write_text(json.dumps({
        "snapshot": args.snapshot.name, "prompt": PROMPT,
        "fixture": manifest["corpus_sha256"], "results": results,
    }, indent=2))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        read_images(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        main()
