"""Documents service: saves Markdown documents outside the project, per project, with secrets redacted.

The project id is the shared project identity (the same as memory and knowledge), so a project's documents
are found again from any session.
"""

import asyncio

from app.capabilities.documents.schemas import DocumentInfo, DocumentList, SavedDocument
from app.capabilities.filesystem import FilesystemService
from app.capabilities.project import ProjectService
from app.capabilities.project.identity import identify_project
from app.memory.privacy import Redactor
from app.providers.documents import DocumentStore


class DocumentsService:
    def __init__(
        self,
        store: DocumentStore,
        project: ProjectService,
        files: FilesystemService,
        *,
        redactor: Redactor | None = None,
    ) -> None:
        self._store = store
        self._project = project
        self._files = files
        self._redactor = redactor or Redactor()

    async def save(self, kind: str, title: str, content: str, path: str = ".") -> SavedDocument:
        project = await identify_project(self._project, self._files, path)
        text, redacted = self._redactor.redact(content)
        clean_title, _ = self._redactor.redact(title)
        stored = await asyncio.to_thread(self._store.save, project[:16], kind, clean_title, text)
        return SavedDocument(
            location=stored.location,
            kind=stored.kind,
            title=stored.title,
            bytes=stored.bytes,
            redacted=redacted,
        )

    async def recent(self, kind: str | None = None, path: str = ".", limit: int = 20) -> DocumentList:
        project = await identify_project(self._project, self._files, path)
        stored = await asyncio.to_thread(self._store.recent, project[:16], kind, limit)
        return DocumentList(
            documents=[
                DocumentInfo(
                    location=d.location, kind=d.kind, title=d.title, created_at=d.created_at, bytes=d.bytes
                )
                for d in stored
            ]
        )
