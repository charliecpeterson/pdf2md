"""MinerU CLI adapter for high-accuracy scanned and structurally difficult PDFs.

MinerU runs in its own environment. This module translates its native middle JSON
into pdf2md types, while pdf2md re-renders every source crop and owns all output.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter, deque
from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from pdf2md import __version__
from pdf2md.cache import content_hash
from pdf2md.engines.base import EngineResult
from pdf2md.engines.streaming import ANSI_ESCAPE, capture_output
from pdf2md.logging import Progress, get_logger
from pdf2md.scan_deskew import PreparedScan, deskew_scanned_pdf, restore_source_geometry
from pdf2md.schema import BBox, Block, BlockType, FigureLabels, FigureRef, TableData
from pdf2md.tables import html_to_gfm

log = get_logger("engines.mineru")
_TASK_TIMEOUT_SECONDS = 6 * 60 * 60
_HEARTBEAT_SECONDS = 60.0
_WINDOW_PROGRESS = re.compile(
    r"(?P<label>hybrid processing window)\s+(?P<completed>\d+)/(?P<total>\d+)",
    re.IGNORECASE,
)
_COUNTER_PROGRESS = re.compile(
    r"(?P<label>[A-Za-z][A-Za-z0-9 _/-]{0,40}?(?:Predict|Detection|Recognition))"
    r"\s*:.*?\b(?P<completed>\d+)/(?P<total>\d+)\b",
    re.IGNORECASE,
)


def _progress_counter(message: str) -> tuple[str, int, int, str] | None:
    """Read counters MinerU already prints without assigning them false page semantics."""
    clean = ANSI_ESCAPE.sub("", message)
    match = _WINDOW_PROGRESS.search(clean)
    if match:
        return (
            "MinerU processing windows",
            int(match.group("completed")),
            int(match.group("total")),
            "windows",
        )
    match = _COUNTER_PROGRESS.search(clean)
    if not match:
        return None
    label = " ".join(match.group("label").split())
    return (
        f"MinerU {label}",
        int(match.group("completed")),
        int(match.group("total")),
        "items",
    )


def _capture_output(
    process: subprocess.Popen[str],
    progress: Progress,
    *,
    heartbeat_seconds: float = _HEARTBEAT_SECONDS,
) -> deque[str]:
    """Keep the CLI responsive while MinerU runs stages that print no counters."""
    return capture_output(
        process,
        progress,
        _progress_counter,
        still_working="MinerU still working (no new engine output)",
        heartbeat_seconds=heartbeat_seconds,
        debug=lambda message: log.debug("mineru: %s", message),
    )


def _spans(value: Any) -> Iterator[dict[str, Any]]:
    if not isinstance(value, dict):
        return
    for line in value.get("lines") or []:
        yield from line.get("spans") or []
    for block in value.get("blocks") or []:
        yield from _spans(block)


def _text(value: dict[str, Any]) -> str:
    parts = []
    for span in _spans(value):
        content = str(span.get("content") or "")
        if span.get("type") == "inline_equation" and content:
            content = f"${content}$"
        parts.append(content)
    return " ".join(part.strip() for part in parts if part.strip())


def _nested_blocks(value: dict[str, Any], block_type: str) -> list[dict[str, Any]]:
    return [block for block in value.get("blocks") or [] if block.get("type") == block_type]


def _bbox(value: Any, page_height: float) -> BBox | None:
    if not isinstance(value, list) or len(value) != 4:
        return None
    left, top, right, bottom = map(float, value)
    return BBox(left, page_height - top, right, page_height - bottom)


def _union_bbox(items: list[dict[str, Any]], page_height: float) -> BBox | None:
    boxes = [item["bbox"] for item in items
             if isinstance(item.get("bbox"), list) and len(item["bbox"]) == 4]
    if not boxes:
        return None
    return _bbox([min(b[0] for b in boxes), min(b[1] for b in boxes),
                  max(b[2] for b in boxes), max(b[3] for b in boxes)], page_height)


def _translate_middle(document: dict[str, Any], mineru_version: str = "unknown") -> EngineResult:
    pages = document.get("pdf_info")
    if not isinstance(pages, list) or not pages:
        # MinerU 4 documents a different output contract; reading it as 3.x would
        # translate to an empty document that the coverage audit calls complete.
        raise RuntimeError(
            "MinerU output has no `pdf_info` page list (keys: "
            f"{sorted(document)}); this adapter reads the MinerU 3.x middle JSON"
        )
    blocks: list[Block] = []
    tables: list[TableData] = []
    figures: list[FigureRef] = []
    page_sizes: dict[int, tuple[float, float]] = {}
    unmapped: Counter[str] = Counter()
    serial = 0

    def block_id(page: int, kind: str) -> str:
        nonlocal serial
        serial += 1
        return f"#/mineru/{page}/{kind}/{serial}"

    def footnotes(item: dict[str, Any], kinds: tuple[str, ...], page: int,
                  height: float) -> None:
        for note in (n for kind in kinds for n in _nested_blocks(item, kind)):
            if text := _text(note):
                blocks.append(Block(
                    block_id(page, "footnote"), BlockType.FOOTNOTE, text, page,
                    _bbox(note.get("bbox"), height), engine="mineru",
                ))

    for page_info in pages:
        if not isinstance(page_info, dict) or not isinstance(page_info.get("preproc_blocks"), list):
            raise RuntimeError("Expected MinerU 3.x page with a preproc_blocks list")
        page = int(page_info.get("page_idx", 0)) + 1
        width, height = map(float, page_info.get("page_size") or (0, 0))
        page_sizes[page] = (width, height)
        for item in page_info.get("preproc_blocks") or []:
            kind = item.get("type")
            bbox = _bbox(item.get("bbox"), height)
            if kind == "list":
                for entry in item.get("blocks") or []:
                    blocks.append(Block(
                        block_id(page, "list"), BlockType.LIST, _text(entry), page,
                        _bbox(entry.get("bbox"), height), engine="mineru",
                    ))
                continue
            if kind in {"text", "title"}:
                block_type = BlockType.HEADING if kind == "title" else BlockType.PARAGRAPH
                blocks.append(Block(
                    block_id(page, kind), block_type, _text(item), page, bbox,
                    engine="mineru",
                ))
                continue
            if kind == "interline_equation":
                blocks.append(Block(
                    block_id(page, "equation"), BlockType.EQUATION, _text(item), page,
                    bbox, engine="mineru",
                ))
                continue
            if kind == "table":
                # A Critical Stability Constants table carries two captions (the ligand,
                # then "Other values in Vol.1, p.269") and up to three footnotes holding
                # the conditions its value markers stand for and the bibliography; taking
                # the first caption and no footnote dropped them all without a marker.
                captions = _nested_blocks(item, "table_caption")
                caption = "\n".join(filter(None, (_text(c) for c in captions)))
                if caption:
                    blocks.append(Block(
                        block_id(page, "caption"), BlockType.CAPTION, caption, page,
                        _union_bbox(captions, height), engine="mineru",
                    ))
                table_span = next(
                    (span for span in _spans(item) if span.get("type") == "table"), None
                )
                html = str((table_span or {}).get("html") or "")
                gfm, spanning = html_to_gfm(html) if html else ("", False)
                table_id = block_id(page, "table")
                blocks.append(Block(table_id, BlockType.TABLE, "", page, bbox, engine="mineru"))
                tables.append(TableData(
                    table_id, page, bbox, gfm=gfm,
                    html=html if spanning else None, has_spanning_cells=spanning,
                ))
                footnotes(item, ("table_footnote",), page, height)
                continue
            if kind in {"image", "chart"}:
                caption_blocks = _nested_blocks(item, "image_caption") + _nested_blocks(
                    item, "chart_caption"
                )
                caption = "\n".join(filter(None, (_text(c) for c in caption_blocks))) or None
                body_blocks = _nested_blocks(item, "image_body") + _nested_blocks(
                    item, "chart_body"
                )
                labels_text = "\n".join(filter(None, (_text(body) for body in body_blocks)))
                figure_id = block_id(page, "figure")
                blocks.append(Block(
                    figure_id, BlockType.FIGURE, "", page, bbox, engine="mineru"
                ))
                figures.append(FigureRef(
                    figure_id,
                    page,
                    bbox,
                    caption=caption,
                    caption_bbox=_union_bbox(caption_blocks, height),
                    labels=(
                        FigureLabels(
                            labels_text,
                            0.7,
                            "printed text read by MinerU; verify against the source crop",
                        )
                        if labels_text else None
                    ),
                ))
                footnotes(item, ("image_footnote", "chart_footnote"), page, height)
                continue
            # A kind this adapter has no mapping for still printed something; dropping it
            # would leave a region no block accounts for while coverage reads complete.
            if text := _text(item):
                unmapped[str(kind)] += 1
                blocks.append(Block(
                    block_id(page, "other"), BlockType.OTHER, text, page, bbox,
                    engine="mineru", extra={"mineru_type": kind},
                ))

    if unmapped:
        log.warning(
            "MinerU block kinds with no pdf2md mapping were kept as plain text: %s",
            ", ".join(f"{kind} ({count})" for kind, count in sorted(unmapped.items())),
        )
    return EngineResult(
        blocks,
        tables,
        figures,
        page_sizes,
        engine_versions={"mineru": mineru_version, "pdf2md": __version__},
    )


class MinerUEngine:
    name = "mineru"

    def __init__(
        self, executable: str = "mineru", *, deskew_scans: bool = True, force_ocr: bool = False
    ) -> None:
        path = Path(executable).expanduser()
        resolved = str(path.resolve()) if path.parent != Path(".") else shutil.which(executable)
        if not resolved or not Path(resolved).is_file():
            raise RuntimeError(
                f"MinerU executable not found: {executable}. Install it in a separate "
                "environment and set mineru_executable in the config."
            )
        self.executable = resolved
        self.deskew_scans = deskew_scans
        self.force_ocr = force_ocr
        probe = subprocess.run(
            [self.executable, "--version"], capture_output=True, text=True, check=False
        )
        self.version = (probe.stdout or probe.stderr).strip() or "unknown"
        # 3.x prints "mineru, version 3.x". The 4.5 CLI inserts a colon
        # and prints the Python version on a second line.
        release = re.search(r"(?i)\bmineru[, ]+\s*(?:version:?\s+)?v?(\d+)\.", self.version)
        if release and int(release[1]) != 3:
            raise RuntimeError(
                f"{self.version} is incompatible with the MinerU 3.x middle JSON adapter. "
                "Use mineru[all]==3.4.4 in the separate MinerU environment."
            )

    def cache_identity(self) -> str:
        return (
            f"{self.executable}:{self.version}:deskew={self.deskew_scans}"
            f":force_ocr={self.force_ocr}"
        )

    def convert(self, pdf_path: Path) -> EngineResult:
        log.info("mineru converting %s", pdf_path)
        progress = Progress(log)
        prepared_input = (
            deskew_scanned_pdf(pdf_path)
            if self.deskew_scans
            else nullcontext(PreparedScan(pdf_path, {}))
        )
        with prepared_input as prepared, \
                tempfile.TemporaryDirectory(prefix="pdf2md-mineru-") as temp:
            if prepared.angles:
                details = ", ".join(
                    f"page {page}: {angle:+g}°"
                    for page, angle in prepared.angles.items()
                )
                log.info("deskewed scanned pages before MinerU: %s", details)
            output = Path(temp)
            arguments = ["-b", "hybrid-engine", "--effort", "high", "--image-analysis", "true"]
            if self.force_ocr:
                # MinerU's default method, `auto`, decides for itself whether to trust an
                # embedded text layer; --force-ocr is the caller saying it must not.
                arguments.extend(["-m", "ocr"])
            command = [
                self.executable, "-p", str(prepared.path), "-o", str(output), *arguments,
            ]
            environment = os.environ.copy()
            # MinerU's one-hour default expires on large high-effort documents.
            environment.setdefault(
                "MINERU_TASK_RESULT_TIMEOUT_SECONDS", str(_TASK_TIMEOUT_SECONDS)
            )
            process = subprocess.Popen(
                command,
                env=environment,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                bufsize=1,
            )
            tail = _capture_output(process, progress)
            returncode = process.wait()
            if returncode != 0:
                detail = "\n".join(tail)
                raise RuntimeError(f"MinerU failed with exit code {returncode}: {detail}")
            middle = list(output.rglob("*_middle.json"))
            if len(middle) != 1:
                raise RuntimeError(f"MinerU produced {len(middle)} middle JSON files, expected 1")
            native = middle[0].read_bytes()
            result = _translate_middle(json.loads(native), self.version)
            restore_source_geometry(result, prepared.angles)
            # MinerU's coordinates are in the PDF it read, which deskewing may have
            # replaced, so a replay needs that PDF's hash and the angles beside the JSON.
            result.native_output = {
                "mineru-middle.json": native,
                "mineru-run.json": json.dumps({
                    "mineru_version": self.version,
                    "arguments": arguments,
                    "input_sha256": content_hash(prepared.path),
                    "deskew_angles": {str(page): angle for page, angle in prepared.angles.items()},
                }, indent=2).encode(),
            }
            return result
