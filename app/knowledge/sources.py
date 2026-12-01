"""Ports through which the engine reads a project (and, later, other sources).

The engine never reads files itself: a :class:`DocumentSource` lists and reads them (the project
adapter reuses the project scanner and the filesystem rules), and an optional :class:`CodeStructure`
gives the definitions of a source file (the adapter reuses Code Intelligence). Git history and
external documentation will be other implementations of :class:`DocumentSource`.
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SourceFile:
    path: str
    size: int
    language: str | None = None
    unit: str = "."


@dataclass(frozen=True)
class SourceSnapshot:
    root: str
    project_id: str  # stable identity of the project (e.g. hash of its absolute path)
    files: tuple[SourceFile, ...]
    truncated: bool = False


@dataclass(frozen=True)
class Span:
    """A top-level definition of a source file."""

    name: str
    start_line: int
    end_line: int


class DocumentSource(Protocol):
    async def snapshot(self, path: str) -> SourceSnapshot:
        """The files of the project containing ``path``. Raises ``KnowledgeError`` for an invalid path."""
        ...

    async def project_id(self, path: str) -> tuple[str, str]:
        """``(root, project_id)`` of the project containing ``path``, without listing its files."""
        ...

    async def read(self, path: str) -> str:
        """Text of a file. Raises ``UnreadableDocument`` when it cannot be read as text."""
        ...


class CodeStructure(Protocol):
    async def definitions(self, path: str) -> list[Span] | None:
        """Top-level definitions with their lines; None when the language is not understood."""
        ...
