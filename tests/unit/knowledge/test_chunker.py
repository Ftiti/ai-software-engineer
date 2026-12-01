"""Chunking by structure: Markdown headings, code definitions, line windows, paragraphs (FR-004)."""

from itertools import pairwise

from app.knowledge import Chunker, Document, DocumentKind, Span
from app.knowledge.loaders import content_hash


def document(path: str, text: str, kind: DocumentKind) -> Document:
    return Document(id=path, path=path, kind=kind, text=text, hash=content_hash(text))


MARKDOWN = """\
# Guide

Intro paragraph.

## Install

Run `uv sync`.

```bash
# not a heading inside a code fence
uv run app
```

## Use

### Search

Call search_knowledge.
"""


def test_markdown_is_split_by_headings_with_their_path() -> None:
    chunks = Chunker().chunk(document("docs/guide.md", MARKDOWN, DocumentKind.DOCUMENTATION))
    assert [(c.section, c.start_line, c.end_line) for c in chunks] == [
        ("Guide", 1, 3),
        ("Guide > Install", 5, 12),
        ("Guide > Use", 14, 14),
        ("Guide > Use > Search", 16, 18),
    ]
    assert "# not a heading inside a code fence" in chunks[1].text  # fences are not headings
    assert all(c.document_id == "docs/guide.md" for c in chunks) and [c.index for c in chunks] == [0, 1, 2, 3]


CODE = "\n".join(
    [
        "import os",
        "",
        "LIMIT = 3",
        "",
        "class A:",
        "    def run(self):",
        "        return 1",
        "",
        "def helper():",
        "    return 2",
        "",
        "print(helper())",
    ]
)


def test_code_is_split_by_definitions() -> None:
    spans = [Span("A", 5, 7), Span("helper", 9, 10)]
    chunks = Chunker().chunk(document("app/a.py", CODE, DocumentKind.SOURCE), spans)
    assert [(c.section, c.start_line, c.end_line) for c in chunks] == [
        ("module", 1, 3),
        ("A", 5, 7),
        ("helper", 9, 10),
        ("module", 12, 12),
    ]


def test_long_definitions_and_unknown_languages_become_overlapping_windows() -> None:
    lines = [f"line {i} " + "x" * 40 for i in range(1, 101)]
    chunker = Chunker(size=500, overlap=100)
    chunks = chunker.chunk(document("app/big.go", "\n".join(lines), DocumentKind.SOURCE))
    assert len(chunks) > 5 and all(len(c.text) <= 500 for c in chunks)
    assert chunks[0].start_line == 1 and chunks[-1].end_line == 100
    assert all(b.start_line <= a.end_line for a, b in pairwise(chunks))  # overlap
    in_class = chunker.chunk(
        document("app/big.py", "\n".join(lines), DocumentKind.SOURCE), [Span("Big", 1, 100)]
    )
    assert all(c.section == "Big" for c in in_class) and len(in_class) == len(chunks)


def test_text_paragraphs_are_packed_up_to_the_size() -> None:
    text = "\n\n".join(f"Paragraph {i}. " + "word " * 30 for i in range(10))
    chunks = Chunker(size=400, overlap=50).chunk(document("notes.txt", text, DocumentKind.TEXT))
    assert 3 <= len(chunks) <= 6 and all(len(c.text) <= 400 for c in chunks)
    assert chunks[0].text.startswith("Paragraph 0.") and "Paragraph 1." in chunks[0].text


def test_chunk_ids_follow_content_and_duplicates_are_dropped() -> None:
    chunker = Chunker()
    text = "# A\n\nsame\n\n# B\n\nsame\n"
    first = chunker.chunk(document("x.md", text, DocumentKind.DOCUMENTATION))
    assert len({c.id for c in first}) == len(first)
    moved = chunker.chunk(document("x.md", "# New\n\nadded\n\n" + text, DocumentKind.DOCUMENTATION))
    assert {c.id for c in first} <= {c.id for c in moved}  # unchanged sections keep their id
    other_file = chunker.chunk(document("y.md", text, DocumentKind.DOCUMENTATION))
    assert not {c.id for c in first} & {c.id for c in other_file}


def test_empty_and_blank_documents_have_no_chunk() -> None:
    assert Chunker().chunk(document("e.txt", "\n\n  \n", DocumentKind.TEXT)) == []
