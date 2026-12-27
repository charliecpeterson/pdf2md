"""Offline checks of the retrieval experiment, including counterexamples."""

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def scripts_path(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))


def passage(key, text, kind="paragraph", context=None):
    sources = [dict(block_id=key, role="primary", page=1, source_page="source.pdf#page=1")]
    if context:
        sources.append(sources[0] | dict(block_id=context, role="context"))
    return dict(id=key, content_types=[kind], sources=sources, markdown="document.md",
                display_text=text, retrieval_text=text)


def test_ambiguous_numbers_do_not_propagate_links():
    from probe_linked_evidence import index_links

    doc = dict(figures=[dict(caption="FIG. 2. First", block_id="a"),
                        dict(caption="Figure 2: Second", block_id="b")],
               blocks=[dict(id="c", type="equation", text=r"z \tag{2}", extra={}),
                       dict(id="d", type="equation", text=r"x \tag{2.4}", extra={})])
    labels, related = index_links(doc, [passage("p", "In Fig. 2(a) we apply Eq. (2.4).")])
    assert labels == {("equation", "2"): "c", ("equation", "2.4"): "d"}
    assert related == {"d": {"p"}}


def test_number_and_link_arms_have_distinct_destinations():
    from probe_linked_evidence import index_links, score, selections

    doc = dict(figures=[], blocks=[
        dict(id="f", type="equation", extra=dict(equation_number="1"), text="x"),
    ])
    passages = [passage(str(i), "optical trap charge") for i in range(3)]
    passages += [passage("other", "optical trap", "equation"),
                 passage("p", "The optical setup."), passage("f", "x", "equation", "p")]
    arms = selections("Find equation 1 for optical trap charge", passages,
                      index_links(doc, passages))
    assert {arm: [p["id"] for p in ps] for arm, ps in arms.items()} == {
        "lexical": ["0", "1", "2"], "type": ["other", "0", "1"],
        "number": ["f", "0", "1"], "linked": ["f", "p", "0"],
        "adjacent": ["f", "p", "0"],
        "preserve": ["f", "0", "p"],
    }
    assert not score(arms["number"], ["f", "p"])["discussion"]
    assert score(arms["linked"], ["f", "p"])["both"]
    assert not score(arms["linked"], [None, "p"])["both"]


def test_topic_follows_only_an_unambiguous_mention():
    from probe_linked_evidence import index_links, selections

    doc = dict(figures=[dict(caption=f"Figure {i}. Diagram", block_id=str(i)) for i in (1, 2)],
               blocks=[])
    query = "Find the figure for coal density"
    for mention, expected in [("Fig. 2a", "2"), ("Fig. 2 and Fig. 1", "1")]:
        passages = [passage("1", "density", "figure"), passage("2", "unrelated", "figure"),
                    passage("p", f"Coal density in {mention}")]
        arms = selections(query, passages, index_links(doc, passages))
        assert arms["linked"][0]["id"] == expected
        assert arms["number"][0]["id"] == "1"


def test_evaluation_pins_passage_bytes_and_provenance_links(tmp_path):
    import json

    from probe_linked_evidence import evaluate, index_links, link_digest

    from pdf2md.cache import content_hash

    version = tmp_path / "paper" / "v1"
    version.mkdir(parents=True)
    path = version / "passages.jsonl"
    prov = version / "provenance.json"
    doc = dict(source_sha256="paper", figures=[dict(caption="Figure 1", block_id="f")], blocks=[])
    passages = [
        passage("f", "figure 1", "figure") | {"document": {"id": "paper"}},
        passage("p", "See Fig. 1 for the drum") | {"document": {"id": "paper"}},
    ]
    prov.write_text(json.dumps(doc))
    path.write_text("".join(json.dumps(p) + "\n" for p in passages))
    pins = dict(targets={"q": ["f", "p"]}, passages={"paper": content_hash(path)},
                links={"paper": link_digest(index_links(doc, passages))})
    bank = [dict(id="q", kind="figure", number="1", source_sha256="paper",
                 visual_page=1, discussion_page=1, topic="drum")]
    rows = evaluate(tmp_path, bank, pins)["q"]
    assert list(rows) == ["named", "topic"]
    assert rows["topic"]["linked"]["ids"] == ["f", "p"]
    assert rows["named"]["adjacent"]["ids"] == ["f", "p"]
    assert rows["named"]["linked"]["both"]
    prov.write_text(json.dumps(doc | {"figures": []}))
    with pytest.raises(ValueError, match="reference links changed"):
        evaluate(tmp_path, bank, pins)
    path.write_text("")
    with pytest.raises(ValueError, match="snapshot changed"):
        evaluate(tmp_path, bank, pins)


def test_contradictory_labels_do_not_free_a_duplicate_number():
    from probe_linked_evidence import index_links

    doc = dict(figures=[], blocks=[
        dict(id="a", type="equation", text=r"x \tag{2.1}", extra=dict(equation_number="2.2")),
        dict(id="b", type="equation", text=r"y \tag{2.1}", extra={}),
        dict(id="c", type="equation", text=r"z \tag{2.3}", extra=dict(equation_number="2.3")),
    ])
    refs = [passage("p", "Eq. (2.1), Eq. (2.2) and Eq. (2.3)")]
    labels, related = index_links(doc, refs, reject_conflicts=True)
    assert labels == {("equation", "2.3"): "c"}
    assert related == {"c": {"p"}}


def test_protected_selection_respects_unknown_or_conflicting_references():
    from probe_reference_validation import protected

    a, b, c = [passage(letter, letter) for letter in "abc"]
    fig = passage("f", "diagram", "figure")
    eq = passage("e", "equation", "equation")
    arms = dict(lexical=[a, b, fig], preserve=[eq, a, c])
    labels = {("equation", "2.1"): "e", ("figure", "1"): "f"}
    assert protected("equation 2.1", arms, labels) == ([eq, a, b], "named")
    assert protected("the equation", arms, labels) == ([eq, a, b], "topic")
    for query in ("equation 2.10", "equation 2.1 and figure 1", "figure 1"):
        assert protected(query, arms, labels) == (arms["lexical"], "unresolved")
    arms["lexical"] = [a, b, c]
    assert protected("equation 2.1", arms, labels) == ([a, b, c], "full")


def test_reserved_slot_displaces_prose_only_for_resolved_named_queries():
    from probe_caption_retrieval import trial
    from probe_linked_evidence import index_links

    doc = dict(figures=[dict(caption="Figure 1. Trap", block_id="f")], blocks=[])
    passages = [passage(str(i), "optical trap charge") for i in range(3)]
    passages += [passage("p", "Setup in Fig. 1."), passage("f", "diagram", "figure")]
    links = index_links(doc, passages)
    targets = ["f", "p"]
    query = "Find figure 1 for optical trap charge"
    result = trial(query, passages, links, targets)
    assert result["status"] == "full"
    assert result["protected"]["ids"] == ["0", "1", "2"]
    assert result["reserved"]["ids"] == ["f", "0", "p"]
    assert result["reserved"]["both"]
    for label in ("4", "1 and figure 2"):
        result = trial(query.replace("1", label), passages, links, targets)
        assert result["status"] == "unresolved"
        assert result["reserved"] == result["lexical"]


def test_masked_caption_recovery_does_not_reuse_or_mutate_original_links():
    from copy import deepcopy
    from dataclasses import asdict

    from probe_caption_retrieval import masked_captions

    from pdf2md.schema import BBox, Block, BlockType, FigureRef

    image = BBox(10, 200, 180, 100)
    near = BBox(10, 90, 180, 70)
    far = BBox(10, 60, 180, 30)
    for box, expected in [(near, "f"), (far, None)]:
        caption = Block("c", BlockType.CAPTION, "Figure 3. Energy.", 1, box,
                        extra={"figure_caption_of": "f"})
        figure = FigureRef("f", 1, image, caption.text, box, asset_path="assets/f.png")
        doc = dict(figures=[asdict(figure)], blocks=[
            asdict(Block("f", BlockType.FIGURE, "", 1, image)), asdict(caption),
        ])
        original = deepcopy(doc)
        assert masked_captions(doc) == [dict(id="c", page=1, expected="f", assigned=expected)]
        assert doc == original


def test_integer_destinations_require_unique_labels_and_independent_coordinates():
    from probe_integer_labels import compare

    box = dict(x0=5, x1=95, y0=50, y1=10)
    eq = dict(id="e", page=1, type="equation", text="x+1", bbox=box, extra={})
    numbered = eq | dict(extra={"equation_number": "1"})
    before = dict(figures=[], blocks=[eq])
    after = dict(figures=[], blocks=[numbered])
    pages = {"1": [1, 2]}
    printed = [(1, "1", 90, 20), (2, "2", 90, 20), (1, "2", 110, 20)]
    assert compare(before, after, pages, printed) == {
        "1": dict(page=1, poppler=["e"], before=None, after="e"),
        "2": dict(page=1, poppler=[], before=None, after=None),
    }
    after["blocks"].append(numbered | dict(id="other"))
    assert compare(before, after, pages, printed)["1"]["after"] is None
    with pytest.raises(ValueError, match="unique printed numbers"):
        compare(before, after, {"1": [1], "2": [1]}, printed)
