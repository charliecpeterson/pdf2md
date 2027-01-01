"""Literal passage search returns citation and review context from completed bundles."""

from __future__ import annotations

import hashlib
import json

from typer.testing import CliRunner

from pdf2md.cli import app
from pdf2md.search import find_passages, search_bundles


def _bundle(root, name: str, source: bytes, version: int, passages: list[dict]):
    document = root / f"{name}-{hashlib.sha256(source).hexdigest()[:8]}"
    document.mkdir(parents=True, exist_ok=True)
    (document / "source.pdf").write_bytes(source)
    bundle = document / f"v{version}"
    bundle.mkdir()
    (bundle / "provenance.json").write_text("{}")
    (bundle / "passages.jsonl").write_text(
        "".join(json.dumps(passage) + "\n" for passage in passages)
    )
    return bundle


def _passage(text: str, *, page: int = 2, review=None) -> dict:
    return {
        "id": "passage-1",
        "document": {"title": "Correlation-consistent basis sets"},
        "section_breadcrumb": [
            {"id": "root", "title": "Paper"},
            {"id": "methods", "title": "II. Basis sets"},
        ],
        "display_text": text,
        "sources": [{
            "block_id": "#/texts/4",
            "page": page,
            "source_page": f"../source.pdf#page={page}",
            "role": "primary",
        }],
        "authority": "text",
        "review": {
            "needs_review": bool(review),
            "dispositions": review or [],
        },
    }


def test_find_passages_normalizes_case_and_whitespace(tmp_path):
    bundle = _bundle(
        tmp_path,
        "paper",
        b"paper",
        1,
        [_passage(
            "Systematic convergence of both Hartree-Fock and correlation\n"
            "energies towards their respective CBS limits are observed.",
            review=["action_required"],
        )],
    )

    match = find_passages(bundle, "systematic convergence")[0]

    assert match.title == "Correlation-consistent basis sets"
    assert match.page == 2
    assert match.section == "II. Basis sets"
    assert match.authority == "text"
    assert match.review_dispositions == ("action_required",)
    assert match.source == f"{bundle.parent / 'source.pdf'}#page=2"
    assert "Systematic convergence" in match.excerpt


def test_long_excerpt_does_not_cut_words_at_its_edges(tmp_path):
    bundle = _bundle(
        tmp_path,
        "paper",
        b"paper",
        1,
        [_passage("prefixword " * 30 + "target phrase " + "suffixword " * 30)],
    )

    excerpt = find_passages(bundle, "target phrase")[0].excerpt

    assert excerpt.startswith("…prefixword ")
    assert excerpt.endswith(" suffixword…")


def test_corpus_search_uses_only_latest_completed_version(tmp_path):
    old = _bundle(tmp_path, "paper", b"paper", 1, [_passage("obsolete phrase")])
    latest = _bundle(tmp_path, "paper", b"paper", 2, [_passage("current phrase")])

    assert search_bundles(tmp_path) == [latest]
    assert find_passages(tmp_path, "obsolete phrase") == []
    assert [match.passage_id for match in find_passages(tmp_path, "current phrase")] == [
        "passage-1"
    ]
    assert old.exists()


def test_find_cli_prints_source_and_review_status(tmp_path):
    bundle = _bundle(
        tmp_path,
        "paper",
        b"paper",
        1,
        [_passage("Systematic convergence is observed.", review=["action_required"])],
    )

    result = CliRunner().invoke(
        app,
        ["find", str(bundle), "systematic convergence"],
    )

    assert result.exit_code == 0
    assert "Correlation-consistent basis sets" in result.stdout
    assert "p2  §II. Basis sets  authority=text  review=ACTION_REQUIRED" in result.stdout
    assert '"Systematic convergence is observed."' in result.stdout
    assert f"{bundle.parent / 'source.pdf'}#page=2" in result.stdout
    assert "1 match" in result.stdout


def test_find_cli_returns_one_when_nothing_matches(tmp_path):
    bundle = _bundle(tmp_path, "paper", b"paper", 1, [_passage("different text")])

    result = CliRunner().invoke(app, ["find", str(bundle), "missing phrase"])

    assert result.exit_code == 1
    assert "no matches for 'missing phrase'" in result.stdout


def test_quote_pages_are_narrowed_only_with_support(tmp_path, monkeypatch):
    from pdf2md import enrich

    class FakePage:
        def __init__(self, text):
            self.text = text

        def text_lines(self, box):
            return self.text

    pages = {1: FakePage("Repeated words. End"), 2: FakePage("Start repeated words. Caption")}
    monkeypatch.setattr(enrich.GlyphIndex, "__enter__", lambda self: self)
    monkeypatch.setattr(enrich.GlyphIndex, "__exit__", lambda *args: None)
    monkeypatch.setattr(enrich.GlyphIndex, "__init__", lambda *args: None)
    monkeypatch.setattr(enrich.GlyphIndex, "page_chars", lambda self, page: pages[page])
    passage = _passage("Repeated words. End Start repeated words. Caption", page=1)
    passage["document"]["id"] = hashlib.sha256(b"paper").hexdigest()
    passage["sources"] += _passage("", page=2)["sources"]
    for source in passage["sources"]:
        source["bbox"] = dict(x0=0, y0=12, x1=2, y1=1)
    passage["sources"][1]["role"] = "caption"
    bundle = _bundle(tmp_path, "paper", b"paper", 1, [passage])
    hit, = find_passages(bundle, "caption")
    assert (hit.page, hit.matched_roles, hit.location) == (2, ("caption",), "text_layer")
    assert hit.matched_sources == [passage["sources"][1]]
    pages[1] = FakePage("caption")
    hit, = find_passages(bundle, "passage-1", by_id=True, quote="Caption")
    assert (hit.page, hit.matched_roles, hit.location) == (2, ("caption",), "text_layer")
    pages[1] = FakePage("Repeated words. End")
    pages[2] = FakePage("Start repeated words. Cap tion")
    hit, = find_passages(bundle, "words. caption")
    assert (hit.page, hit.location) == (2, "text_layer_spacing")
    for query, location in [("repeated words", "text_layer"), ("end start", "block")]:
        hit, = find_passages(bundle, query)
        assert (hit.page, hit.source, hit.pages, hit.location) == (None, None, (1, 2), location)
    pages[1] = None
    assert find_passages(bundle, "caption")[0].pages == (1, 2)
    pages[1] = FakePage("Unrelated")
    (bundle.parent / "source.pdf").write_bytes(b"changed")
    assert find_passages(bundle, "caption")[0].pages == (1, 2)


def test_json_id_lookup_includes_adjacent_evidence(tmp_path):
    passages = [_passage(word) | {"id": word} for word in ("before", "main", "after")]
    bundle = _bundle(tmp_path, "paper", b"paper", 1, passages)
    finding = dict(block_id="another", page=2, disposition="action_required", reason="check")
    (bundle / "review.json").write_text(json.dumps({"items": [finding]}))
    args = ["find", str(bundle), "main", "--id", "--neighbors", "1"]
    result = CliRunner().invoke(app, [*args, "--json", "--full"])
    assert result.exit_code == 0
    match, = json.loads(result.stdout)
    assert match["passage"] == passages[1]
    assert match["neighbors"] == [passages[0], passages[2]]
    assert match["findings"] == [finding]
    assert CliRunner().invoke(app, [*args, "--full"]).exit_code == 2
    result = CliRunner().invoke(app, ["find", str(bundle), "missing", "--json"])
    assert result.exit_code == 1 and json.loads(result.stdout) == []


def test_json_hits_carry_what_a_citation_needs_and_nothing_twice(tmp_path):
    passages = [
        _passage("Table 2") | {"id": "table", "authority": "source_image",
                               "assets": [{"path": "assets/table.png", "type": "table_image"}]},
        _passage("after") | {"id": "after"},
    ]
    bundle = _bundle(tmp_path, "paper", b"paper", 1, passages)
    items = [
        dict(block_id="#/texts/4", page=2, disposition="action_required", reason="merged rows"),
        dict(block_id="#/texts/4", page=2, disposition="informational", reason="image-backed"),
    ]
    (bundle / "review.json").write_text(json.dumps({"items": items}))
    args = ["find", str(bundle), "table", "--neighbors", "1", "--json"]
    match, = json.loads(CliRunner().invoke(app, args).stdout)
    assert match == {
        "passage_id": "table",
        "version_dir": str(bundle.resolve()),
        "title": "Correlation-consistent basis sets",
        "section": "II. Basis sets",
        "pages": [2],
        "links": [f"{(bundle.parent / 'source.pdf').resolve()}#page=2"],
        "location": "block",
        "matched_roles": ["primary"],
        "authority": "source_image",
        "excerpt": "Table 2",
        "assets": ["assets/table.png"],
        "findings": [{"page": 2, "reason": "merged rows"}],
        "neighbors": [{"passage_id": "after", "authority": "text", "excerpt": "after"}],
    }


def test_quote_check_is_confined_to_the_cited_passage(tmp_path):
    passages = [
        _passage("Strong field\nat 4 mT") | {"id": "main"},
        _passage("Weak field at 4 MT") | {"id": "next"},
    ]
    bundle = _bundle(tmp_path, "paper", b"paper", 1, passages)
    args = ["find", str(bundle), "main", "--id", "--neighbors", "1", "--json", "--quote"]
    result = CliRunner().invoke(app, [*args, "field at 4 mT"])
    assert result.exit_code == 0
    match, = json.loads(result.stdout)
    assert match["location"] == "block" and match["passage_id"] == "main"
    for quote in ("field at 4 MT", "Weak field", "Strong field at 5 mT"):
        result = CliRunner().invoke(app, [*args, quote])
        assert result.exit_code == 1 and json.loads(result.stdout) == []
    assert CliRunner().invoke(app, [*args, "  "]).exit_code == 2
    assert CliRunner().invoke(app, ["find", str(bundle), "field", "--quote", "4"]).exit_code == 2
    _bundle(tmp_path, "other", b"other", 1, passages)
    assert CliRunner().invoke(app, ["find", str(tmp_path), *args[2:], "field"]).exit_code == 2
