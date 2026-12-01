"""Adapters giving the knowledge engine read access to the project, by reusing what exists:

* :class:`ProjectDocumentSource`: file discovery from the Project Understanding scanner (workspace
  rules, ``.gitignore``, vendored folders skipped, file budget), languages from its rules, units from
  its model, and reading through the :class:`FilesystemService` (secrets stay invisible).
* :class:`CodeIntelligenceStructure`: top-level definitions of a source file from Code Intelligence.
"""

import asyncio
import hashlib

from app.capabilities.code_intelligence import CodeIntelligenceService
from app.capabilities.code_intelligence.exceptions import CodeIntelligenceError
from app.capabilities.code_intelligence.schemas import SymbolKind
from app.capabilities.filesystem import FilesystemService
from app.capabilities.filesystem.exceptions import FilesystemError
from app.capabilities.project import ProjectService
from app.capabilities.project.detector import language_of
from app.capabilities.project.exceptions import ProjectError
from app.knowledge.exceptions import KnowledgeError, UnreadableDocument
from app.knowledge.sources import SourceFile, SourceSnapshot, Span

_DEFINITIONS = frozenset({SymbolKind.CLASS, SymbolKind.FUNCTION})


class ProjectDocumentSource:
    def __init__(self, project: ProjectService, files: FilesystemService) -> None:
        self._project = project
        self._files = files
        self._roots: dict[str, tuple[str, str]] = {}

    async def snapshot(self, path: str) -> SourceSnapshot:
        try:
            listing = await self._project.files(path)
        except ProjectError as exc:
            raise KnowledgeError(str(exc)) from exc
        units = sorted(listing.units, key=lambda u: -1 if u == "." else len(u), reverse=True)
        project_id = self._identity(listing.root)
        self._roots[path] = (listing.root, project_id)
        return SourceSnapshot(
            root=listing.root,
            project_id=project_id,
            files=tuple(
                SourceFile(
                    path=f.path,
                    size=f.size,
                    language=rule.name if (rule := language_of(f.path)) else None,
                    unit=next((u for u in units if u == "." or f.path.startswith(f"{u}/")), "."),
                )
                for f in listing.files
            ),
            truncated=listing.truncated,
        )

    async def project_id(self, path: str) -> tuple[str, str]:
        if path not in self._roots:
            await self.snapshot(path)
        return self._roots[path]

    async def read(self, path: str) -> str:
        try:
            return (await asyncio.to_thread(self._files.read_file, path)).content
        except FilesystemError as exc:
            raise UnreadableDocument(str(exc)) from exc

    def _identity(self, root: str) -> str:
        """Stable id of a project: the hash of its absolute folder (two checkouts are two projects)."""
        absolute = self._files.validator.workspace_root / root
        return hashlib.sha256(str(absolute).encode()).hexdigest()


class CodeIntelligenceStructure:
    def __init__(self, code: CodeIntelligenceService) -> None:
        self._code = code

    async def definitions(self, path: str) -> list[Span] | None:
        try:
            analysis = await asyncio.to_thread(self._code.analyze_file, path)
        except (CodeIntelligenceError, FilesystemError):
            return None  # language not understood or file not parsable: line windows instead
        return [
            Span(name=s.name, start_line=s.line, end_line=s.end_line)
            for s in analysis.symbols
            if s.parent == analysis.module and s.kind in _DEFINITIONS
        ]
