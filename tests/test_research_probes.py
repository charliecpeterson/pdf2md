"""The model probes must be scoreable offline without loading the models."""

import json
from pathlib import Path

import pytest

HERE = Path(__file__).parent


@pytest.fixture(autouse=True)
def scripts_path(monkeypatch):
    monkeypatch.syspath_prepend(str(HERE.parent / "scripts"))


def test_answer_matches_preserve_symbols_and_word_boundaries():
    from agent_benchmark import score_answer

    expected = {"kind": "contains", "accepted": ["mu", "µ", "μ"]}
    assert score_answer("The symbol is μ.", expected)
    for answer in ("ν", "volume", "insufficient evidence", ""):
        assert not score_answer(answer, expected)
    assert not score_answer("gasoline", {"kind": "contains_all", "accepted_groups": [["gas"]]})
    assert not score_answer("?", {"kind": "exact", "accepted": ["!"]})
    assert score_answer("−1", {"kind": "number", "value": -1})
    assert score_answer("− 1", {"kind": "number", "value": -1})
    assert not score_answer("−1", {"kind": "number", "value": 1})


def test_quote_support_requires_a_unique_passage_on_the_cited_page():
    from probe_answer_support import grade, support

    quote = "The gas phase"
    source = dict(page=2, role="primary", block_id="a")
    record = dict(id="x", authority="text", display_text="The gas\nphase.", sources=[source])
    assert support([record], 2, quote) == ("located", record)
    assert support([record], 1, quote) == ("wrong_page", None)
    assert support([record], 2, "The Gas phase") == ("not_found", None)
    assert support([record], 2, "gas phase") == ("too_short", None)
    assert support([record, record], 2, quote) == ("ambiguous", None)
    extra = dict(page=3, role="context", block_id="b")
    assert support([record | {"sources": [source, extra]}], 2, quote) == ("multiple_pages", None)
    q = dict(answer={"kind": "exact", "accepted": ["gas"]}, evidence_block_ids=["b"], pdf_pages=[2])
    reply = dict(answer="gas", page=2, quote=quote)
    # Even a matching answer, page and quote can come from a different block.
    graded = grade(q, [record], reply, "quote")
    assert graded["joint"] and not graded["checked"]
    q["evidence_block_ids"] = ["a"]
    assert grade(q, [record], reply, "quote")["checked"]


def test_numbered_answer_must_cite_the_supporting_primary_region():
    from probe_answer_support import grade

    source = dict(page=4, role="primary", block_id="b")
    first = dict(id="other", authority="text", sources=[source | {"block_id": "a"}])
    second = dict(id="match", authority="text", sources=[source])
    q = dict(answer={"kind": "exact", "accepted": ["gas"]}, evidence_block_ids=["b"], pdf_pages=[4])
    answer = dict(answer="gas", page=4, excerpt=2)
    assert grade(q, [first, second], answer, "index")["checked"]
    for index in (-1, 0, 1, 3):
        result = grade(q, [first, second], answer | {"excerpt": index}, "index")
        assert result["joint"] and not result["checked"]
    second["sources"] = [source | {"role": "context"}, source | {"page": 5}]
    assert not grade(q, [first, second], answer, "index")["checked"]
    q["answer"] = {"kind": "refusal"}
    refusal = dict(answer="insufficient evidence", page=0, excerpt=0)
    assert grade(q, [first, second], refusal, "index")["checked"]
    assert not grade(q, [first, second], refusal | {"excerpt": 2}, "index")["checked"]


def test_word_pair_probe_preserves_order_on_ties_and_values_adjacency():
    from probe_rank import rank

    texts = ["balance of kinetic", "kinetic balance", "kinetic balance", "thermal equilibrium"]
    assert rank("kinetic balance", texts, 3) == [1, 2, 0]
    assert rank("entropy", texts, 3) == []


def test_numbered_trial_uses_prompt_order_and_records_incomplete_replies(monkeypatch):
    import probe_answer_support as probe

    question = dict(question="Which gas?", answer={"kind": "exact", "accepted": ["argon"]},
                    pdf_pages=[2], evidence_block_ids=["b"], id="test")
    passages = {
        key: dict(id=key, markdown="paper.md", authority="text", display_text=text, retrieval_text=text,
                  sources=[dict(page=page, role="primary", block_id=key, source_page="page")])
        for key, page, text in (("a", 1, "oxygen"), ("b", 2, "argon"))
    }
    reply = {"message": {"content": '{"answer":"argon","page":2,"excerpt":1}'},
             "prompt_eval_count": 42, "eval_count": 8, "done_reason": "stop"}

    def ask(prompt, evidence, **kwargs):
        assert evidence == "Excerpt 1 · PDF pages [2]\nargon\n\nExcerpt 2 · PDF pages [1]\noxygen"
        return reply

    monkeypatch.setattr(probe, "ask", ask)
    args = (question, passages, "top3", "index", "local", "", [1, 2], ["b", "a"])
    result = probe.trial(*args)
    assert result["checked"] and result["located_id"] == "b"
    reply["done_reason"] = "length"
    failed = probe.trial(*args)
    assert failed["failure"] == "incomplete generation" and failed["joint"] is False
    assert failed["prompt_tokens"] == 42 and failed["output_tokens"] == 8


@pytest.mark.parametrize(("tier", "note", "body"), [
    ("basic", "standalone", [0.097, 0.267, 0.901, 0.421]),
    ("flash", "nested", [0.1, 0.269, 0.9, 0.421]),
])
def test_native_mineru4_table_bounds(tier, note, body):
    import probe_mineru4 as kit

    data = json.loads((HERE / "fixtures/mineru4" / f"{tier}.json").read_text())
    result = kit.check(data)
    assert (result["tier"], result["note"], result["body"]) == (tier, note, body)
    data["is_full_document"] = False
    with pytest.raises(ValueError, match="truncated"):
        kit.check(data)


def test_table_probe_preserves_signs_and_refuses_duplicate_keys():
    from eval_scan_degradation import score_table_rows
    from probe_paddle18 import table_grid

    grid = table_grid("<fcel>Title<lcel><nl><fcel>Ion<ecel><fcel>−3.5<nl><fcel>Y<fcel>3.5")
    assert grid == [["Ion", "", "−3.5"], ["Y", "3.5"]]
    rows = [("t", i, row) for i, row in enumerate(grid)]
    truth = {"columns": ["energy"], "rows": [{"key": "Y", "values": ["-3.5"]}]}
    assert score_table_rows(rows, truth)["counts"] == {
        "agree": 0, "disagree": 1, "tool_refused": 0,
    }
    assert score_table_rows(rows + rows, truth)["counts"] == {
        "agree": 0, "disagree": 0, "tool_refused": 1,
    }


def test_book_probe_uses_distinct_evidence_within_budget(monkeypatch):
    import probe_book_evidence as books

    records = [
        {"id": str(i), "pages": [i], "text": text} for i, text in enumerate(
            ("energy energy energy", "energy energy", "energy", "spin", "state"), 1
        )
    ]
    visual = [1, 5, 4]
    assert books.select(records, "energy", "top3")[1] == [1, 2, 3]
    assert books.select(records, "energy", "visual", visual)[1] == [1, 4, 5]
    assert books.select(records, "energy", "mixed", visual)[1] == [1, 2, 5]
    text, pages, ids = books.select(records, "energy", "adjacent")
    assert pages == [1, 2, 3, 4] and ids == ["1", "2", "3", "4"]
    assert text.count("PDF pages") == 4
    monkeypatch.setattr(books, "BUDGET", books.TOKENIZER.count("PDF pages [1]\nenergy energy energy"))
    assert books.select(records, "energy", "adjacent") == (
        "PDF pages [1]\nenergy energy energy", [1], ["1"],
    )


def test_local_chat_binds_the_png_to_the_numbered_excerpt(monkeypatch):
    import io

    import probe_book_evidence as books

    sent = []

    def capture(request, timeout):
        sent.append(json.loads(request.data)["messages"])
        return io.BytesIO(b'{}')

    monkeypatch.setattr(books.urllib.request, "urlopen", capture)
    books.chat("local", "read", {})
    books.chat("local", "read", {}, image=(2, b"png"))
    assert sent == [
        [{"role": "user", "content": "read"}],
        [{"role": "user", "content": "read\n\nThe attached source image belongs to excerpt 2.",
          "images": ["cG5n"]}],
    ]


def test_image_selection_requires_a_visual_primary_region_and_crop():
    from probe_source_images import first_image, region

    source = dict(role="primary", page=2, block_id="b", bbox={"x0": 10})
    visual = dict(content_types=["equation"], sources=[source], assets=[{"type": "source_crop"}],
                  split={"index": 0})
    skipped = [visual | {"content_types": ["table"]}, visual | {"assets": [{"type": "page"}]},
               visual | {"sources": [source | {"bbox": None}, source | {"role": "context"}]}]
    assert first_image(skipped) is None
    assert first_image([*skipped, visual]) == 4
    records = {"more": visual | {"split": {"index": 1}}, "first": visual}
    assert region(records, 2, "b") == visual
    with pytest.raises(ValueError):
        region(records, 3, "b")


def test_split_retrieval_uses_next_distinct_hit_for_shared_top_result():
    from probe_paired_evidence import retrieve

    records = [dict(id="a", text="entropy entropy argon argon"),
               dict(id="b", text="entropy"), dict(id="c", text="argon")]
    assert retrieve(records, "entropy", "argon") == {"joined": ["a", "b"], "split": ["a", "c"]}


def test_paired_grading_checks_each_block_and_requires_a_clean_refusal_when_masked():
    from probe_paired_evidence import assess

    parts = [dict(page=1, block_id=k, answer={"kind": "exact", "accepted": [name]})
             for k, name in (("a", "argon"), ("b", "oxygen"))]
    selected = [dict(id=k, authority="text", sources=[dict(role="primary", page=1, block_id=k)])
                for k in "ab"]
    reply = dict(first=dict(answer="argon", page=1, excerpt=1),
                 second=dict(answer="oxygen", page=1, excerpt=2))
    assert assess(parts, selected, reply, "both")["pair_ok"]
    assert not assess(parts, selected[::-1], reply, "reverse")["pair_ok"]
    assert not assess(parts, selected[:1], reply, "only_first")["pair_ok"]
    reply["second"] = dict(answer="insufficient evidence", page=0, excerpt=0)
    assert assess(parts, selected[:1], reply, "only_first")["pair_ok"]
    assert not assess(parts, selected[:1], reply, "split")["pair_ok"]
    reply["second"]["answer"] = "oxygen"
    assert not assess(parts, selected[:1], reply, "only_first")["pair_ok"]
    reply["second"]["excerpt"] = False
    with pytest.raises(ValueError, match="invalid reply fields"):
        assess(parts, selected[:1], reply, "only_first")
