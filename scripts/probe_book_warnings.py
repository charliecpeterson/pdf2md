"""Replay post-audit warnings from saved book provenance without parsing the PDF."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from agent_benchmark import _document_from_provenance

from pdf2md.conservation import annotate_conservation_warnings
from pdf2md.emit import _SECTION_REF, emit_document
from pdf2md.schema import BlockType
from pdf2md.structure import StructureResult, _book_split_depth

_WARNING = re.compile(r"> \*\*\[pdf2md: action required \([^)]+\): (?:reading order|text layer recall):")
_LINK = re.compile(r"\[([^\[\]\n]+)\]\([^()\n]*?#[^()\n]*\)")


def positions(texts):
    starts = [m.start() == 0 or text[m.start() - 1] == "\n"
              for text in texts for m in _WARNING.finditer(text)]
    return {"total": len(starts), "mid_line": starts.count(False)}


def replay(bundle: Path, output: Path):
    doc = _document_from_provenance(json.loads((bundle / "provenance.json").read_text()))
    manifest = json.loads((bundle / "manifest.json").read_text())
    root = doc.sections
    structure = StructureResult(root, "bookmarks", True, _book_split_depth(root))
    output.mkdir()
    index = {}
    files, _ = emit_document(doc, structure, output, {"title": manifest["document"]["title"]},
                             {}, emission_index=index)
    texts = {f.name: f.read_text() for f in files}
    flags = [f for f in doc.coverage.flags if _WARNING.match(f.marker_text)]
    footnotes = {b.id for b in doc.blocks if b.type == BlockType.FOOTNOTE}
    for flag in flags:
        span = index[flag.block_id]
        text = texts[span["markdown"]][span["start"]:span["end"]]
        if flag.block_id in footnotes:
            text = text.removeprefix("- ")
        if text != span["text"]:
            text = _LINK.sub(lambda m: m[1] if _SECTION_REF.fullmatch(m[1]) else m[0], text)
            if text != span["text"]:
                raise ValueError(f"wrong target block for {flag.block_id}")
    annotate_conservation_warnings(output, flags, index)
    old = positions((bundle / f).read_text() for f in manifest["read"]["markdown"])
    new = positions(f.read_text() for f in files)
    if old["total"] != len(flags) or new["total"] != len(flags):
        raise ValueError(f"warning counts changed: {old}, {len(flags)}, {new}")
    return {"saved": old, "replayed": new}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(args.bundle, args.output)))
