"""Chunking: split a document into pieces that keep their meaning and fit the embedding model.

* **Markdown**: one section per heading, labelled with its heading path ("Architecture > Tools");
  long sections are packed paragraph by paragraph.
* **Source code**: one chunk per top-level definition (class, function) when the language is
  understood (spans from Code Intelligence); the code between definitions (imports, constants) forms
  its own chunks. Other languages are cut into line windows that overlap.
* **Text**: paragraphs packed together.

Every chunk keeps its line range, so results can be cited (``path:12-40``), and is at most
``size`` characters (plus ``overlap`` for line windows). Chunk ids are a hash of the path and the text:
unchanged text keeps its id, and so its embedding, when the rest of the file changes.
"""

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.knowledge.schemas import Chunk, Document, DocumentKind
from app.knowledge.sources import Span

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")
MARKDOWN_EXTENSIONS = (".md", ".mdx", ".markdown")
CODE_KINDS = frozenset({DocumentKind.SOURCE, DocumentKind.TEST})


@dataclass(frozen=True)
class _Piece:
    text: str
    section: str
    start_line: int  # 1-based, inclusive
    end_line: int


class Chunker:
    def __init__(self, size: int = 1500, overlap: int = 200) -> None:
        if overlap >= size:
            raise ValueError("overlap must be lower than size")
        self._size = size
        self._overlap = overlap

    def chunk(self, document: Document, spans: Sequence[Span] | None = None) -> list[Chunk]:
        lines = document.text.split("\n")
        if document.path.lower().endswith(MARKDOWN_EXTENSIONS):
            pieces = self._markdown(lines)
        elif document.kind in CODE_KINDS and spans:
            pieces = self._code(lines, spans)
        elif document.kind in CODE_KINDS:
            pieces = self._windows(lines, 1, "")
        else:
            pieces = self._pack(lines, 1, "")
        return self._to_chunks(document, pieces)

    # -- Strategies ------------------------------------------------------------------------------

    def _markdown(self, lines: list[str]) -> list[_Piece]:
        pieces: list[_Piece] = []
        headings: list[str] = []
        start, in_fence = 0, False
        for index, line in enumerate(lines):
            if _FENCE.match(line):
                in_fence = not in_fence
            match = None if in_fence else _HEADING.match(line)
            if match and index > start:
                pieces += self._pack(lines[start:index], start + 1, " > ".join(headings))
                start = index
            if match:
                level = len(match.group(1))
                headings = [*headings[: level - 1], match.group(2).strip()]
        pieces += self._pack(lines[start:], start + 1, " > ".join(headings))
        return pieces

    def _code(self, lines: list[str], spans: Sequence[Span]) -> list[_Piece]:
        pieces: list[_Piece] = []
        cursor = 1  # next line not yet covered
        for span in sorted(spans, key=lambda s: s.start_line):
            if span.start_line < cursor:
                continue  # nested in a previous definition
            if span.start_line > cursor:
                pieces += self._pack(lines[cursor - 1 : span.start_line - 1], cursor, "module")
            end = min(span.end_line, len(lines))
            pieces += self._windows(lines[span.start_line - 1 : end], span.start_line, span.name)
            cursor = end + 1
        if cursor <= len(lines):
            pieces += self._pack(lines[cursor - 1 :], cursor, "module")
        return pieces

    def _pack(self, lines: list[str], first_line: int, section: str) -> list[_Piece]:
        """Paragraphs packed up to the size; a paragraph too long on its own is cut in windows."""
        pieces: list[_Piece] = []
        block: list[str] = []
        block_start = first_line

        def flush(end_line: int) -> None:
            nonlocal block
            nonlocal block_start
            while block and not block[-1].strip():  # a range ends at its last non-empty line...
                block.pop()
            while block and not block[0].strip():  # ...and starts at its first
                block.pop(0)
                block_start += 1
            if "".join(block).strip():
                pieces.append(
                    _Piece("\n".join(block).strip("\n"), section, block_start, block_start + len(block) - 1)
                )
            block = []

        for offset, paragraph in _paragraphs(lines):
            start = first_line + offset
            text_length = sum(len(line) + 1 for line in paragraph)
            if text_length > self._size:
                flush(start - 1)
                pieces += self._windows(paragraph, start, section)
                block_start = start + len(paragraph)
                continue
            if block and sum(len(line) + 1 for line in block) + text_length > self._size:
                flush(start - 1)
            if not block:
                block_start = start
            block += paragraph
        flush(first_line + len(lines) - 1)
        return pieces

    def _windows(self, lines: list[str], first_line: int, section: str) -> list[_Piece]:
        """Consecutive lines up to the size; each window repeats about ``overlap`` characters."""
        pieces: list[_Piece] = []
        start = 0
        while start < len(lines):
            end, length = start, 0
            while end < len(lines) and (end == start or length + len(lines[end]) + 1 <= self._size):
                length += len(lines[end]) + 1
                end += 1
            text = "\n".join(lines[start:end])
            if len(text) > self._size + self._overlap:  # one huge line: hard cut
                text = text[: self._size]
            if text.strip():
                pieces.append(_Piece(text, section, first_line + start, first_line + end - 1))
            if end >= len(lines):
                break
            back, carried = end, 0
            while back > start + 1 and carried + len(lines[back - 1]) + 1 <= self._overlap:
                back -= 1
                carried += len(lines[back]) + 1
            start = back
        return pieces

    # -- Output ----------------------------------------------------------------------------------

    @staticmethod
    def _to_chunks(document: Document, pieces: list[_Piece]) -> list[Chunk]:
        chunks: list[Chunk] = []
        seen: set[str] = set()
        for piece in pieces:
            chunk_id = hashlib.sha256(f"{document.path}\n{piece.text}".encode()).hexdigest()[:32]
            if chunk_id in seen:
                continue  # the same text twice in a file is indexed once
            seen.add(chunk_id)
            chunks.append(
                Chunk(
                    id=chunk_id,
                    document_id=document.id,
                    text=piece.text,
                    index=len(chunks),
                    section=piece.section,
                    start_line=piece.start_line,
                    end_line=max(piece.start_line, piece.end_line),
                )
            )
        return chunks


def _paragraphs(lines: list[str]) -> list[tuple[int, list[str]]]:
    """``(offset of the first line, lines)`` of each paragraph; blank lines end paragraphs and are kept
    with the paragraph before them so line numbers stay exact."""
    paragraphs: list[tuple[int, list[str]]] = []
    current: list[str] = []
    start = 0
    for index, line in enumerate(lines):
        if not current:
            start = index
        current.append(line)
        if not line.strip():
            paragraphs.append((start, current))
            current = []
    if current:
        paragraphs.append((start, current))
    return paragraphs
