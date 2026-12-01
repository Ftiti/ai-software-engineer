"""Document loaders: turn the text of a file into a typed :class:`Document`.

A loader declares the files it handles (extensions or exact names) and whether it is ``available``:
the PDF, HTML and DOCX loaders exist so the engine knows these formats, but report them as unsupported
until their library is installed. Loaders never read files: they receive the text from the source.
To support a format, subclass :class:`DocumentLoader` and register it in
:func:`app.knowledge.loaders.default_loaders`.
"""

import hashlib
from collections.abc import Iterable
from typing import ClassVar

from app.knowledge.exceptions import UnsupportedDocument
from app.knowledge.metadata import classify
from app.knowledge.schemas import Document
from app.knowledge.sources import SourceFile


class DocumentLoader:
    name: ClassVar[str]
    extensions: ClassVar[tuple[str, ...]] = ()  # lowercase, with the dot
    filenames: ClassVar[tuple[str, ...]] = ()  # exact names, e.g. "Dockerfile"
    available: ClassVar[bool] = True
    unavailable_reason: ClassVar[str] = ""

    def handles(self, path: str) -> bool:
        name = path.rsplit("/", 1)[-1]
        return name in self.filenames or name.lower().endswith(self.extensions)

    def load(self, file: SourceFile, text: str) -> Document:
        if not self.available:
            raise UnsupportedDocument(
                self.unavailable_reason or f"{self.name} documents are not supported yet"
            )
        cleaned = self.clean(text)
        return Document(
            id=file.path,
            path=file.path,
            kind=classify(file.path, file.language),
            language=file.language,
            unit=file.unit,
            text=cleaned,
            hash=content_hash(text),
        )

    def clean(self, text: str) -> str:
        """Normalise the text before chunking (line endings by default)."""
        return text.replace("\r\n", "\n").replace("\r", "\n")


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class LoaderRegistry:
    def __init__(self, loaders: Iterable[DocumentLoader] = ()) -> None:
        self._loaders: list[DocumentLoader] = []
        for loader in loaders:
            self.register(loader)

    def register(self, loader: DocumentLoader) -> None:
        """Later registrations take precedence, so a plug-in can replace a built-in loader."""
        self._loaders.insert(0, loader)

    def for_path(self, path: str) -> DocumentLoader | None:
        return next((loader for loader in self._loaders if loader.handles(path)), None)

    @property
    def loaders(self) -> list[DocumentLoader]:
        return list(self._loaders)
