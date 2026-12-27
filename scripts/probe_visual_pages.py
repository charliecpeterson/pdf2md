"""Score an entire book visually, with no gold pages used to select candidates.

Run 'render' in the project environment. Run 'rank' with sentence-transformers
and cached ModernVBERT weights. Only page numbers and scores leave the GPU host.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter

MODEL = "ModernVBERT/colmodernvbert"
BASE = "ModernVBERT/colmodernvbert-base"
REVISIONS = {MODEL: "4c604428a6e1a7e33d0fb34837f0cdecbc22026e",
             BASE: "17604b47f51828a5e904557094552bf23fdd9fca"}


def render(book, directory, expected):
    import pypdfium2 as pdfium

    with book.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest not in expected:
        raise ValueError("source hash mismatch")
    directory.mkdir()
    pdf = pdfium.PdfDocument(str(book))
    try:
        for index in range(len(pdf)):
            page = pdf[index]
            bitmap = page.render(scale=96 / 72)
            bitmap.to_pil().save(directory / f"{index + 1:04}.png")
            bitmap.close()
            page.close()
        (directory / "source.json").write_text(json.dumps(dict(sha256=digest, count=len(pdf))))
    finally:
        pdf.close()


def rank(directory, questions, output):
    import torch
    from huggingface_hub import snapshot_download
    from PIL import Image
    from sentence_transformers import MultiVectorEncoder

    for repo, expected in REVISIONS.items():
        weights = snapshot_download(
            repo, revision=expected, local_files_only=True,
            allow_patterns=["*.safetensors", "*.json", "*.jinja", "*.model", "*.txt"],
        )
        if Path(weights).name != expected:
            raise ValueError(f"unexpected cached revision of {repo}")
    source = json.loads((directory / "source.json").read_text())
    queries = {q["id"]: q["question"] for q in questions if q["source_sha256"] == source["sha256"]}
    if not queries:
        raise ValueError("no questions for this book")
    model = MultiVectorEncoder(MODEL, revision=REVISIONS[MODEL], device="cuda").to(torch.bfloat16)
    start = perf_counter()
    scores = []
    with torch.inference_mode():
        encoded = model.encode_query(list(queries.values()), show_progress_bar=False)
        for first in range(1, source["count"] + 1, 4):
            images = []
            for idx in range(first, min(first + 4, source["count"] + 1)):
                with Image.open(directory / f"{idx:04}.png") as image:
                    images.append(image.convert("RGB"))
            pages = model.encode_document(images, batch_size=4, show_progress_bar=False)
            scores.append(model.similarity(encoded, pages).float().cpu())
            if first % 100 == 1:
                print(first, round(perf_counter() - start, 2), flush=True)
    scores = torch.cat(scores, dim=1)
    if scores.shape != (len(queries), source["count"]) or not torch.isfinite(scores).all():
        raise ValueError("invalid page scores")
    ranking = torch.argsort(scores, dim=1, descending=True, stable=True) + 1
    output.write_text(json.dumps({
        "source": source, "model": REVISIONS, "seconds": perf_counter() - start,
        "pages": dict(zip(queries, ranking.tolist(), strict=True)),
    }))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["render", "rank"])
    parser.add_argument("directory", type=Path)
    parser.add_argument("questions", type=Path)
    parser.add_argument("path", type=Path, help="PDF to render or result file for ranking")
    args = parser.parse_args()
    bank = json.loads(args.questions.read_text())["questions"]
    if args.action == "render":
        render(args.path, args.directory, {q["source_sha256"] for q in bank})
    else:
        rank(args.directory, bank, args.path)
