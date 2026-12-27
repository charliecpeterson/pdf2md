"""Passages keep retrieval context stable and source-addressable."""

from __future__ import annotations

import json

from jsonschema import Draft202012Validator

from pdf2md.passage_split import split_passage_text
from pdf2md.passage_tokenizer import load_passage_tokenizer
from pdf2md.passages import build_passages, load_passage_schema, write_passages
from pdf2md.schema import (
    BBox,
    Block,
    BlockType,
    CoverageFlag,
    CoverageReport,
    CoverageStatus,
    Document,
    FigureRef,
    Section,
    SectionKind,
    SourceSpan,
    TableData,
)
from pdf2md.search import _load_passages


class _WordTokenizer:
    id = "test-whitespace-v1"
    model_max_tokens = None

    def count(self, text: str) -> int:
        return len(text.split())


def _document(blocks: list[Block], *, doc_id: str = "a" * 64) -> Document:
    root = Section(
        "root",
        "Book",
        0,
        SectionKind.FRONT_MATTER,
        1,
        children=[Section(
            "chapter-1",
            "Chapter 1",
            1,
            SectionKind.CHAPTER,
            1,
            block_ids=[block.id for block in blocks],
        )],
    )
    doc = Document(
        doc_id,
        "/books/source.pdf",
        doc_id,
        1,
        max(block.page for block in blocks),
        root,
        blocks=blocks,
    )
    doc.coverage = CoverageReport(
        doc_id,
        total_blocks=len(blocks),
        emitted=len(blocks),
        cropped=0,
        flagged=0,
        dropped=0,
    )
    return doc


def _passages(doc: Document) -> list[dict]:
    emission_index = {
        block.id: {"markdown": "01_chapter-1.md", "text": block.text}
        for block in doc.blocks
    }
    return build_passages(
        doc,
        {"title": "Example Book", "authors": ["A. Author"]},
        [],
        {},
        emission_index=emission_index,
    )


def test_passages_are_stable_across_one_block_edit():
    before = _document([
        Block("#/p1", BlockType.PARAGRAPH, "first paragraph", 1,
              BBox(10, 100, 200, 80)),
        Block("#/p2", BlockType.PARAGRAPH, "second paragraph", 1,
              BBox(10, 70, 200, 50)),
    ])
    after = _document([
        Block("#/p1", BlockType.PARAGRAPH, "first paragraph", 1,
              BBox(10, 100, 200, 80)),
        Block("#/p2", BlockType.PARAGRAPH, "revised second paragraph", 1,
              BBox(10, 70, 200, 50)),
    ], doc_id="b" * 64)

    old = _passages(before)
    new = _passages(after)

    assert [record["id"] for record in old] == [record["id"] for record in new]
    assert old[0]["content_hash"] == new[0]["content_hash"]
    assert old[1]["content_hash"] != new[1]["content_hash"]
    assert old[0]["next_id"] == old[1]["id"]
    assert old[1]["previous_id"] == old[0]["id"]
    assert old[0]["previous_id"] is None and old[1]["next_id"] is None


def test_passages_keep_all_primary_and_context_spans_without_changing_identity():
    paragraph = Block("p", BlockType.PARAGRAPH, "The explanation continues on the next page.",
                      1, BBox(10, 90, 200, 70))
    equation = Block("eq", BlockType.EQUATION, "x = y", 2, BBox(10, 100, 200, 80))
    doc = _document([paragraph, equation])
    before = _passages(doc)
    paragraph.source_spans = [SourceSpan(1, paragraph.bbox), SourceSpan(2, BBox(10, 700, 200, 680))]
    after = _passages(doc)
    assert [(p["id"], p["content_hash"], p["display_text"]) for p in after] == [
        (p["id"], p["content_hash"], p["display_text"]) for p in before]
    assert after[0]["sources"] == [
        {"block_id": "p", "page": 1, "bbox": {"x0": 10, "y0": 90, "x1": 200, "y1": 70},
         "source_page": "../source.pdf#page=1", "role": "primary"},
        {"block_id": "p", "page": 2, "bbox": {"x0": 10, "y0": 700, "x1": 200, "y1": 680},
         "source_page": "../source.pdf#page=2", "role": "primary"},
    ]
    assert [(s["block_id"], s["page"], s["role"]) for s in after[1]["sources"]] == [
        ("eq", 2, "primary"), ("p", 1, "context"), ("p", 2, "context")]
    validator = Draft202012Validator(load_passage_schema())
    for passage in after:
        validator.validate(passage)


def test_passage_carries_context_source_review_and_authority():
    equation = Block(
        "#/e",
        BlockType.EQUATION,
        "E = mc^2",
        2,
        BBox(20, 300, 220, 260),
        coverage_status=CoverageStatus.CROPPED,
        extra={"crop_path": "assets/equation.png"},
        engine="mineru",
    )
    doc = _document([equation])
    doc.coverage.flags.append(CoverageFlag(
        equation.id,
        2,
        "equation: image is authoritative",
        "marker",
        disposition="source_dependent",
        severity="none",
        content_impact="low",
    ))

    passage = _passages(doc)[0]

    assert passage["document"] == {
        "id": "a" * 64,
        "key": "81d00dfc1279b891",
        "title": "Example Book",
        "authors": ["A. Author"],
        "language": "und",
    }
    assert [section["title"] for section in passage["section_breadcrumb"]] == [
        "Book",
        "Chapter 1",
    ]
    assert passage["content_types"] == ["equation"]
    assert passage["markdown"] == "01_chapter-1.md"
    assert passage["sources"] == [{
        "block_id": "#/e",
        "page": 2,
        "bbox": {"x0": 20, "y0": 300, "x1": 220, "y1": 260},
        "source_page": "../source.pdf#page=2",
        "role": "primary",
    }]
    assert passage["authority"] == "source_image"
    assert passage["review"] == {
        "needs_review": False,
        "dispositions": ["source_dependent"],
    }
    assert passage["assets"] == [{
        "path": "assets/equation.png",
        "type": "source_crop",
        "provenance": "source_render",
    }]
    assert passage["display_text"] == "$$\nE = mc^2\n$$"
    assert passage["retrieval_text"].endswith("\n\n$$\nE = mc^2\n$$")
    assert passage["tokenizer"]["id"] == "pdf2md-unicode-lexical-v1"
    assert passage["tokenizer"]["count"] > 0
    assert passage["tokenizer"]["count"] <= passage["tokenizer"]["limit"]


def test_passage_retrieval_context_names_semantic_role():
    block = Block("#/methods", BlockType.PARAGRAPH, "We optimized each structure.", 1)
    doc = _document([block])

    passage = build_passages(
        doc,
        {"title": "Example Book", "authors": []},
        [],
        {},
        emission_index={block.id: {"markdown": "document.md", "text": block.text}},
        section_roles={"chapter-1": "methods"},
    )[0]

    assert "Semantic role: methods" in passage["retrieval_text"]


def test_a_section_title_over_the_budget_drops_from_context_not_the_document(caplog):
    blocks = [
        Block("#/p1", BlockType.PARAGRAPH, "Log K values follow.", 1),
        Block("#/p2", BlockType.PARAGRAPH, "More values follow.", 1),
    ]
    doc = _document(blocks)
    misread = "Ligand Bibliography " + "Cyclo-tris-7-azo naphthalene " * 30
    doc.sections.children[0].title = misread

    with caplog.at_level("WARNING", logger="pdf2md"):
        records = build_passages(
            doc, {"title": "Book", "authors": []}, [], {},
            tokenizer=_WordTokenizer(), max_tokens=20,
        )

    assert [record["display_text"] for record in records] == [
        "Log K values follow.", "More values follow.",
    ]
    assert all("Section:" not in record["retrieval_text"] for record in records)
    assert all(record["tokenizer"]["count"] <= 20 for record in records)
    assert records[0]["section_breadcrumb"][-1]["title"] == misread
    assert caplog.text.count("section path exceeds passage_max_tokens (20)") == 1


def test_an_author_list_over_the_budget_drops_from_context_not_the_document(caplog):
    """The splitter cannot split a context, so one that fills the budget alone used
    to raise from `_split_oversized` and take the finished parse with it."""
    blocks = [
        Block("#/p1", BlockType.PARAGRAPH, "Log K values follow.", 1),
        Block("#/p2", BlockType.PARAGRAPH, "More values follow.", 1),
    ]
    authors = [f"Author {index}" for index in range(40)]

    with caplog.at_level("WARNING", logger="pdf2md"):
        records = build_passages(
            _document(blocks), {"title": "Book", "authors": authors}, [], {},
            tokenizer=_WordTokenizer(), max_tokens=20,
        )

    assert [record["display_text"] for record in records] == [
        "Log K values follow.", "More values follow.",
    ]
    assert all(record["retrieval_text"].startswith("Document: Book\nSection:")
               for record in records)
    assert all(record["tokenizer"]["count"] <= 20 for record in records)
    assert records[0]["document"]["authors"] == authors
    assert caplog.text.count("document author list exceeds passage_max_tokens (20)") == 1


def test_a_title_over_the_budget_leaves_passages_without_context(caplog):
    blocks = [Block("#/p1", BlockType.PARAGRAPH, "Log K values follow.", 1)]
    misread = "running text read as a title " * 10

    with caplog.at_level("WARNING", logger="pdf2md"):
        records = build_passages(
            _document(blocks), {"title": misread, "authors": []}, [], {},
            tokenizer=_WordTokenizer(), max_tokens=20,
        )

    assert [record["retrieval_text"] for record in records] == ["Log K values follow."]
    assert records[0]["document"]["title"] == misread
    assert caplog.text.count("document title exceeds passage_max_tokens (20)") == 1


class _CharTokenizer:
    """Every character is a token, so a context of N characters leaves the budget
    minus N for the passage: the near-miss, where a context fits and nothing else does."""

    id = "test-char-v1"
    model_max_tokens = None

    def count(self, text: str) -> int:
        return len(text)


def test_passages_are_built_whatever_the_block_sizes(caplog):
    """No block, table, title or budget ends the conversion. The engine has already
    run by the time passages are built, so a raise here costs the whole parse."""
    table = "| Element | Value |\n|---|---|\n" + "\n".join(
        f"| X{index} | {index}.{index} |" for index in range(60)
    )
    blocks = [
        Block("#/p0", BlockType.PARAGRAPH, "x", 1),
        Block("#/p1", BlockType.PARAGRAPH, "word " * 2000, 1),
        Block("#/p2", BlockType.PARAGRAPH, "a" * 5000, 1),
        Block("#/l1", BlockType.LIST, "\n".join(f"- item {index}" for index in range(300)), 1),
        Block("#/c1", BlockType.CODE, "print(1)\n" * 400, 1),
        Block("#/t1", BlockType.TABLE, "", 1),
    ]
    sizes = {}
    for tokenizer in (_WordTokenizer(), _CharTokenizer()):
        for max_tokens in (1, 2, 20, 60, 512):
            doc = _document(blocks)
            doc.tables = [TableData("#/t1", 1, None, gfm=table)]
            records = build_passages(
                doc, {"title": "A Title Of Five Words", "authors": ["A. Author"]}, [], {},
                tokenizer=tokenizer, max_tokens=max_tokens,
            )
            assert {record["sources"][0]["block_id"] for record in records} == {
                block.id for block in blocks
            }
            sizes[tokenizer.id, max_tokens] = max(
                record["tokenizer"]["count"] for record in records
            )

    assert all(size <= max_tokens for (_, max_tokens), size in sizes.items()), sizes
    assert len(sizes) == 10


def test_passage_schema_validates_docling_and_mineru_records(tmp_path):
    schema = load_passage_schema()
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)

    blocks = [
        Block("#/docling", BlockType.PARAGRAPH, "Docling text", 1,
              BBox(0, 10, 10, 0), engine="docling"),
        Block("#/mineru", BlockType.PARAGRAPH, "MinerU text", 1,
              BBox(20, 10, 30, 0), engine="mineru"),
    ]
    doc = _document(blocks)
    records = _passages(doc)
    for record in records:
        validator.validate(record)

    passages_path, schema_path, count = write_passages(
        tmp_path,
        doc,
        {"title": "Example Book", "authors": ["A. Author"]},
        [tmp_path / "document.md"],
        {},
        emission_index={
            block.id: {"markdown": "document.md", "text": block.text}
            for block in blocks
        },
    )
    assert count == 2
    assert len(passages_path.read_text().splitlines()) == 2
    assert json.loads(schema_path.read_text()) == schema


def test_prose_splits_on_paragraph_and_sentence_boundaries_after_context():
    text = (
        "First sentence has four words. Second sentence also has four.\n\n"
        "Third paragraph stays intact."
    )
    tokenizer = _WordTokenizer()
    parts = split_passage_text(
        text,
        BlockType.PARAGRAPH,
        lambda part: f"fixed context words\n\n{part}",
        tokenizer,
        10,
    )

    assert parts == [
        "First sentence has four words.",
        "Second sentence also has four.",
        "Third paragraph stays intact.",
    ]
    assert all(tokenizer.count(f"fixed context words\n\n{part}") <= 10 for part in parts)


def test_lists_and_code_split_only_between_lines_when_lines_fit():
    tokenizer = _WordTokenizer()
    for content_type, text in (
        (BlockType.LIST, "- alpha beta\n- gamma delta\n- epsilon zeta"),
        (BlockType.CODE, "alpha = one\nbeta = two\ngamma = three"),
    ):
        parts = split_passage_text(
            text,
            content_type,
            lambda part: f"context words\n{part}",
            tokenizer,
            8,
        )

        assert parts == ["\n".join(text.splitlines()[:2]), text.splitlines()[2]]
        assert all(tokenizer.count(f"context words\n{part}") <= 8 for part in parts)


def test_table_continuations_repeat_caption_and_header_without_splitting_rows():
    caption = Block(
        "#/caption", BlockType.CAPTION, "Table 1. Energies in hartree.", 1,
        BBox(10, 200, 200, 180),
    )
    table_block = Block(
        "#/table", BlockType.TABLE, "", 1, BBox(10, 175, 200, 80)
    )
    doc = _document([caption, table_block])
    doc.tables = [TableData(
        table_block.id,
        1,
        table_block.bbox,
        "| State | Energy (Eh) |\n| --- | --- |\n"
        "| 1s | -0.50 |\n| 2s | -0.12 |\n| 2p | -0.11 |",
        source_crop="assets/table.png",
    )]
    tokenizer = _WordTokenizer()
    records = build_passages(
        doc,
        {"title": "Book"},
        [],
        {},
        tokenizer=tokenizer,
        max_tokens=36,
    )
    table_records = [record for record in records if record["sources"][0]["block_id"] == "#/table"]

    assert len(table_records) == 3
    for record, row in zip(table_records, ("| 1s | -0.50 |", "| 2s | -0.12 |", "| 2p | -0.11 |")):
        assert record["display_text"].startswith(
            "Table caption: Table 1. Energies in hartree.\n\n"
            "| State | Energy (Eh) |\n| --- | --- |"
        )
        assert record["display_text"].endswith(row)
        assert record["tokenizer"]["count"] <= 36
        assert record["content_types"] == ["table", "caption"]
        assert record["assets"][0]["path"] == "assets/table.png"
        assert record["authority"] == "text"
        assert [source["block_id"] for source in record["sources"]] == [
            "#/table", "#/caption",
        ]


def test_equation_and_figure_passages_carry_nearby_explanatory_sources():
    equation_context = Block(
        "#/equation-context",
        BlockType.PARAGRAPH,
        "The rest energy follows from mass equivalence.",
        1,
        BBox(10, 250, 200, 230),
    )
    equation = Block(
        "#/equation", BlockType.EQUATION, "E = mc^2", 1,
        BBox(50, 220, 150, 200),
    )
    figure_context = Block(
        "#/figure-context",
        BlockType.PARAGRAPH,
        "Figure 2 compares the resulting energy levels.",
        1,
        BBox(10, 180, 200, 160),
    )
    figure = Block(
        "#/figure", BlockType.FIGURE, "", 1, BBox(20, 150, 190, 40)
    )
    doc = _document([equation_context, equation, figure_context, figure])
    doc.figures = [FigureRef(
        figure.id,
        1,
        figure.bbox,
        caption="Figure 2. Energy levels",
        caption_bbox=BBox(20, 38, 190, 25),
        asset_path="assets/figure.png",
    )]

    records = _passages(doc)
    equation_record = next(
        record for record in records if record["sources"][0]["block_id"] == equation.id
    )
    figure_record = next(
        record for record in records if record["sources"][0]["block_id"] == figure.id
    )

    assert equation_record["display_text"].startswith(
        "Explanatory context: The rest energy follows from mass equivalence."
    )
    assert equation_record["content_types"] == ["equation", "paragraph"]
    assert [source["block_id"] for source in equation_record["sources"]] == [
        equation.id, equation_context.id,
    ]
    assert figure_record["display_text"].startswith(
        "Referring text: Figure 2 compares the resulting energy levels."
    )
    assert figure_record["content_types"] == ["figure", "caption", "paragraph"]
    assert [source["block_id"] for source in figure_record["sources"]] == [
        figure.id, figure.id, figure_context.id,
    ]
    assert [source["role"] for source in figure_record["sources"]] == [
        "primary", "caption", "context",
    ]


def test_huggingface_passage_tokenizer_loads_from_local_model(tmp_path):
    from tokenizers import Tokenizer
    from tokenizers.models import WordLevel
    from tokenizers.pre_tokenizers import Whitespace
    from transformers import PreTrainedTokenizerFast

    backend = Tokenizer(WordLevel(
        {"[UNK]": 0, "alpha": 1, "beta": 2},
        unk_token="[UNK]",
    ))
    backend.pre_tokenizer = Whitespace()
    PreTrainedTokenizerFast(
        tokenizer_object=backend,
        unk_token="[UNK]",
    ).save_pretrained(tmp_path)

    tokenizer = load_passage_tokenizer(f"hf:{tmp_path}")

    assert tokenizer.id == f"huggingface:{tmp_path}"
    assert tokenizer.count("alpha beta") == 2


def test_passages_reject_limit_above_embedding_tokenizer_capacity():
    tokenizer = _WordTokenizer()
    tokenizer.model_max_tokens = 8
    doc = _document([
        Block("#/p", BlockType.PARAGRAPH, "short text", 1, BBox(0, 10, 10, 0))
    ])

    try:
        build_passages(doc, {"title": "Book"}, [], {}, tokenizer=tokenizer, max_tokens=9)
    except ValueError as exc:
        assert str(exc) == (
            "passage_max_tokens 9 exceeds tokenizer model_max_length 8"
        )
    else:
        raise AssertionError("passage limit above tokenizer capacity was accepted")


def test_passage_tokenizer_spec_rejects_unknown_kind():
    try:
        load_passage_tokenizer("unknown")
    except ValueError as exc:
        assert str(exc) == (
            "passage_tokenizer must be 'lexical' or 'hf:<model-or-local-path>'"
        )
    else:
        raise AssertionError("unknown tokenizer kind was accepted")


def test_a_table_marker_is_not_repeated_on_every_continuation():
    # A finding that quotes the source rows it is about is long. Treating it as
    # part of the repeated column header made a "header" that exceeded the token
    # budget on its own and failed the whole conversion.
    from pdf2md.passage_split import _split_table

    marker = (
        "> **[pdf2md: action required (high): table structure: dropped_row_content]**\n"
        ">\n"
        "> - 1 printed row carries 3 numbers that reach no cell of the grid: "
        "'Ag2f2 120.0 3 1.34' is missing 120.0, 3, 1.34\n"
        "\n"
    )
    table = (
        "| State | Energy |\n| --- | --- |\n"
        "| 1s | -0.50 |\n| 2s | -0.12 |\n| 2p | -0.11 |"
    )
    # Tight budget: the table still splits, the column header still repeats, and
    # the marker is carried by no continuation. Previously this raised and took
    # the conversion down with it.
    parts = _split_table(marker + table, lambda text: text, _WordTokenizer(), 20)
    assert len(parts) > 1
    for part in parts:
        assert "| State | Energy |" in part
    assert not any("pdf2md" in part for part in parts[1:])

    # Roomy budget: the marker rides with the first passage, and only that one.
    roomy = _split_table(marker + table, lambda text: text, _WordTokenizer(), 60)
    assert roomy[0].startswith("> **[pdf2md:")
    assert not any("pdf2md" in part for part in roomy[1:])


def test_an_unrepeatable_table_header_degrades_instead_of_aborting():
    # A caption plus a very wide column header can exceed the budget on its own.
    # Raising here lost the whole document; three of ten unseen papers converted
    # to nothing because of one table.
    from pdf2md.passage_split import _split_table

    header = "| " + " | ".join(f"column {n} of many" for n in range(12)) + " |"
    text = "\n".join([
        "Table caption: a long caption that is itself most of the budget here.",
        "",
        header,
        "|" + "|".join(["---"] * 12) + "|",
        "| a | b | c | d | e | f | g | h | i | j | k | l |",
        "| m | n | o | p | q | r | s | t | u | v | w | x |",
    ])
    parts = _split_table(text, lambda t: t, _WordTokenizer(), 20)
    assert parts  # rather than ValueError
    assert sum(len(part.split()) for part in parts) >= len(text.split()) - 8
    for part in parts:
        assert len(part.split()) <= 20 or "\n" not in part


def test_a_header_that_fits_alone_but_leaves_no_room_for_a_row_drops_the_header_for_that_row():
    # A 4,511-page actinide handbook aborted after 95 minutes on one mis-detected table whose header fit the
    # budget exactly and whose row was long: no fragment of the row fit beside the header.
    from pdf2md.passage_split import _split_table

    header = "| " + " | ".join(f"c{n}" for n in range(9)) + " |"  # 19 words
    text = "\n".join([header, "|" + "|".join(["---"] * 9) + "|", "| " + " ".join(f"w{n}" for n in range(60)) + " |"])
    assert len(f"{header}\n|---|".split()) == 20  # the header sits exactly on the 20-word budget

    parts = _split_table(text, lambda t: t, _WordTokenizer(), 20)

    assert parts  # rather than ValueError
    assert all(len(part.split()) <= 20 for part in parts)
    assert {f"w{n}" for n in range(60)} <= {word for part in parts for word in part.split()}


def test_a_passage_holding_a_c1_line_separator_stays_one_jsonl_record(tmp_path):
    """U+0085 ends a line for str.splitlines but not for JSON Lines.

    Production writes with ensure_ascii=False, so a NEL in the source text reaches
    the file raw. A reader splitting with splitlines() cuts the record in half and
    the halves do not parse. Two olmOCR-bench pages died this way.
    """
    nel = chr(0x85)
    blocks = [
        Block("#/p1", BlockType.PARAGRAPH, "before" + nel + "after the separator", 1,
              BBox(0, 10, 10, 0)),
        Block("#/p2", BlockType.PARAGRAPH, "second passage", 1,
              BBox(20, 10, 30, 0)),
    ]
    doc = _document(blocks)
    passages_path, _, count = write_passages(
        tmp_path,
        doc,
        {"title": "Example Book", "authors": ["A. Author"]},
        [tmp_path / "document.md"],
        {},
        emission_index={
            block.id: {"markdown": "document.md", "text": block.text}
            for block in blocks
        },
    )

    raw = passages_path.read_text()
    assert count == 2
    assert nel in raw
    assert raw.count(nel) == 2
    assert len(raw.splitlines()) == 2 + raw.count(nel)
    assert len([line for line in raw.split("\n") if line.strip()]) == 2
    assert len(_load_passages(tmp_path)) == 2


def test_html_passages_keep_data_rows_and_spanning_headers():
    text = (
        '<table><caption>Results</caption><tr><th rowspan="2">Ion</th>'
        '<th colspan="2">E</th></tr><tr><th>A</th><th>B</th></tr>'
        + "\n".join(f"<tr> <th>Y|{i}</th> <td>{i}</td> <td>−2</td></tr>" for i in range(12))
        + "</table>"
    )
    parts = split_passage_text(text, BlockType.TABLE, lambda s: s, _WordTokenizer(), 30)
    assert len(parts) > 1
    for part in parts:
        assert part.startswith("Results\nColumns: 0=Ion | 1-2=E\nColumns: 0=Ion | 1=A | 2=B\n")
        assert len(part.split()) <= 30
    assert [row for part in parts for row in part.splitlines() if row.startswith("Row ")] == [
        f"Row {i + 2}: Y\\|{i} | {i} | −2" for i in range(12)
    ]


def test_oversized_html_cell_keeps_its_coordinates_and_header():
    words = [f"w{i}" for i in range(100)]
    text = ("<table><tr><th>Ion</th><th>Notes</th></tr><tr><td>Y</td><td>"
            + " ".join(words) + "</td></tr></table>")
    parts = split_passage_text(text, BlockType.TABLE, lambda s: s, _WordTokenizer(), 12)
    assert all(len(part.split()) <= 12 for part in parts)
    assert "Columns: 0=Ion | 1=Notes" in parts[0]
    lines = [line for part in parts for line in part.splitlines() if line.startswith("Row ")]
    assert lines[0] == "Row 1, column 0: Y"
    assert [word for line in lines[1:] for word in line.removeprefix("Row 1, column 1: ").split()] == words
