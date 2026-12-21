"""A run that died after its engine finished is finished from the saved engine state."""

from __future__ import annotations

import gzip
import json
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from pdf2md import pipeline
from pdf2md.config import Config
from pdf2md.engines.base import EngineResult
from pdf2md.pipeline import convert_file
from pdf2md.schema import Block, BlockType

_PDF = Path(__file__).parent / "fixtures" / "vector_plot.pdf"
_CONFIG = Config(
    do_formula_enrichment=False,
    detect_scripts=False,
    digitize_figures=False,
    ocr_figures=False,
    page_images=False,
)


class _Engine:
    name = "test"

    def __init__(self):
        self.calls = 0

    def convert(self, pdf_path: Path) -> EngineResult:
        self.calls += 1
        return EngineResult(
            blocks=[Block("#/text/0", BlockType.PARAGRAPH, "converted text", 1)],
            tables=[],
            figures=[],
            page_sizes={1: (612.0, 792.0)},
            engine_versions={"test": "1"},
            native_output={"middle.json": b'{"pdf_info": []}'},
        )


def _dead_pid() -> int:
    """A pid that has certainly exited: a child, waited on, so it is reaped."""
    child = subprocess.Popen([sys.executable, "-c", ""])
    child.wait()
    return child.pid


def _crash_after_parse(monkeypatch, engine, *, config=_CONFIG) -> Path:
    """Run a conversion that dies in emit, and return the version directory it left
    with its claim rewritten to a process that is gone, as a crash leaves it."""
    def die(run):
        raise RuntimeError("emit failed")

    with monkeypatch.context() as patch:
        patch.setattr(pipeline, "_emit_bundle", die)
        with pytest.raises(RuntimeError, match="emit failed"):
            convert_file(_PDF, engine=engine, config=config)
    (claim_path,) = Path(os.environ["PDF2MD_OUT"]).glob("*/v*/claim.json")
    claim = json.loads(claim_path.read_text())
    claim_path.write_text(json.dumps({**claim, "pid": _dead_pid()}))
    return claim_path.parent


@pytest.fixture(autouse=True)
def _out(tmp_path, monkeypatch):
    monkeypatch.setenv("PDF2MD_OUT", str(tmp_path / "out"))


def test_a_crashed_run_is_finished_without_reading_the_source_again(monkeypatch, tmp_path):
    engine = _Engine()
    crashed = _crash_after_parse(monkeypatch, engine)
    assert (crashed / "base-state.json").is_file()
    assert not (crashed / "provenance.json").exists()

    result = convert_file(_PDF, engine=engine, config=_CONFIG)

    assert engine.calls == 1
    assert (result.version, result.failed, result.cached) == (1, False, False)
    assert "converted text" in (result.out_dir / "document.md").read_text()
    derivation = json.loads((result.out_dir / "provenance.json").read_text())[
        "provenance"]["derivation"]
    assert derivation["kind"] == "base"
    assert derivation["resumed"]["parsed_by_this_implementation"] is True
    assert sorted(derivation["resumed"]) == [
        "base_state_sha256", "claimed_at", "parse_fingerprint",
        "parsed_by_this_implementation",
    ]
    native = result.out_dir / "engine-native" / "middle.json.gz"
    assert gzip.decompress(native.read_bytes()) == b'{"pdf_info": []}'
    assert not (result.out_dir / "claim.json").exists()

    # The resumed bundle is the one an identical run is served from.
    again = convert_file(_PDF, engine=engine, config=_CONFIG)
    assert (again.version, again.cached, engine.calls) == (1, True, 1)


def test_a_resumed_bundle_matches_an_uninterrupted_one(monkeypatch, tmp_path):
    whole = convert_file(_PDF, engine=_Engine(), config=_CONFIG)
    monkeypatch.setenv("PDF2MD_OUT", str(tmp_path / "second"))
    engine = _Engine()
    _crash_after_parse(monkeypatch, engine)

    resumed = convert_file(_PDF, engine=engine, config=_CONFIG)

    def read(result, name):
        return (result.out_dir / name).read_text()

    def fingerprint(result):
        return json.loads(read(result, "provenance.json"))["provenance"]["run_fingerprint"]

    assert read(resumed, "document.md") == read(whole, "document.md")
    assert read(resumed, "passages.jsonl") == read(whole, "passages.jsonl")
    assert read(resumed, "base-state.json") == read(whole, "base-state.json")
    assert fingerprint(resumed) == fingerprint(whole)


def test_a_run_still_in_progress_is_not_resumed_from(monkeypatch):
    engine = _Engine()
    crashed = _crash_after_parse(monkeypatch, engine)
    claim = json.loads((crashed / "claim.json").read_text())
    (crashed / "claim.json").write_text(json.dumps({**claim, "pid": os.getpid()}))

    result = convert_file(_PDF, engine=engine, config=_CONFIG)

    assert (engine.calls, result.version) == (2, 2)
    assert (crashed / "base-state.json").is_file()


def test_a_different_configuration_reads_the_source_again(monkeypatch):
    engine = _Engine()
    _crash_after_parse(monkeypatch, engine)

    result = convert_file(_PDF, engine=engine, config=replace(_CONFIG, crop_dpi=300))

    assert engine.calls == 2
    derivation = json.loads((result.out_dir / "provenance.json").read_text())[
        "provenance"]["derivation"]
    assert derivation == {"kind": "base"}


def test_force_reads_the_source_again(monkeypatch):
    engine = _Engine()
    _crash_after_parse(monkeypatch, engine)

    convert_file(_PDF, engine=engine, config=_CONFIG, force=True)

    assert engine.calls == 2


def test_a_state_parsed_by_another_build_is_resumed_and_says_so(monkeypatch):
    """The usual rerun is on a build that fixes what killed the first one."""
    engine = _Engine()
    crashed = _crash_after_parse(monkeypatch, engine)
    claim = json.loads((crashed / "claim.json").read_text())
    (crashed / "claim.json").write_text(
        json.dumps({**claim, "implementation_sha256": "0" * 64})
    )

    result = convert_file(_PDF, engine=engine, config=_CONFIG)

    assert engine.calls == 1
    derivation = json.loads((result.out_dir / "provenance.json").read_text())[
        "provenance"]["derivation"]
    assert derivation["resumed"]["parsed_by_this_implementation"] is False


def test_an_unreadable_saved_state_reads_the_source_again(monkeypatch):
    engine = _Engine()
    crashed = _crash_after_parse(monkeypatch, engine)
    (crashed / "base-state.json").write_text("{not json")

    result = convert_file(_PDF, engine=engine, config=_CONFIG)

    assert (engine.calls, result.failed) == (2, False)
