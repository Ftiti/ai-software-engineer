"""Ports towards the other capabilities, and their adapters (dependency inversion).

The engine depends on two small protocols:

* :class:`CodeInsight` gives language-neutral facts about source files (module, imports, symbol
  names). The adapter reuses the Code Intelligence capability's index; nothing is parsed here.
* :class:`VersionControl` tells which repository, branch and commit a folder belongs to. The adapter
  reuses the Git capability (read-only probe).

Both are optional: without them the model simply has no code facts or no version-control
information. This module is the only one of the engine allowed to import another capability's
service (checked by Graphify and the architecture tests).
"""

from dataclasses import dataclass
from typing import Protocol

from app.capabilities.code_intelligence import CodeIntelligenceService
from app.capabilities.code_intelligence.exceptions import CodeIntelligenceError
from app.capabilities.code_intelligence.schemas import SymbolKind
from app.capabilities.filesystem.exceptions import FilesystemError
from app.capabilities.git import GitService
from app.capabilities.git.exceptions import GitError
from app.capabilities.project.exceptions import IntegrationUnavailable
from app.capabilities.project.schemas import VersionControlInfo

# -- Code facts -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SourceFile:
    path: str
    language: str
    module: str
    imports: tuple[str, ...] = ()  # imported targets, e.g. "fastapi.FastAPI"
    variables: tuple[str, ...] = ()  # module-level variables, e.g. "app"
    classes: tuple[str, ...] = ()
    functions: tuple[str, ...] = ()  # functions and methods


@dataclass(frozen=True, slots=True)
class CodeFacts:
    files: tuple[SourceFile, ...] = ()
    truncated: bool = False

    def under(self, folder: str) -> list[SourceFile]:
        prefix = "" if folder == "." else f"{folder}/"
        return [f for f in self.files if f.path.startswith(prefix)]

    def importers(self, target: str, folder: str = ".") -> list[SourceFile]:
        """Source files below ``folder`` importing ``target`` (or one of its members)."""
        return [
            f for f in self.under(folder) if any(i == target or i.startswith(f"{target}.") for i in f.imports)
        ]

    def restricted_to(self, paths: frozenset[str]) -> "CodeFacts":
        return CodeFacts(tuple(f for f in self.files if f.path in paths), self.truncated)


NO_CODE_FACTS = CodeFacts()


class CodeInsight(Protocol):
    def facts(self, path: str) -> CodeFacts:
        """Facts about the source files below ``path``; raises ``IntegrationUnavailable``."""
        ...


class VersionControl(Protocol):
    async def probe(self, path: str) -> VersionControlInfo | None:
        """Repository containing ``path``, or None (not a repository, VCS unavailable)."""
        ...


# -- Adapters -------------------------------------------------------------------------------------


class CodeIntelligenceInsight:
    """:class:`CodeInsight` over the Code Intelligence capability (one index per analysis)."""

    def __init__(self, service: CodeIntelligenceService) -> None:
        self._service = service

    def facts(self, path: str) -> CodeFacts:
        try:
            index = self._service.index(path)
        except (CodeIntelligenceError, FilesystemError) as exc:
            raise IntegrationUnavailable(f"Code intelligence unavailable: {exc}") from exc
        files = []
        for analysis in index.files:
            module_level = [s for s in analysis.symbols if s.parent == analysis.module]
            files.append(
                SourceFile(
                    path=analysis.path,
                    language=analysis.language,
                    module=analysis.module,
                    imports=tuple(i.target for i in analysis.imports),
                    variables=tuple(s.name for s in module_level if s.kind is SymbolKind.VARIABLE),
                    classes=tuple(s.name for s in analysis.symbols if s.kind is SymbolKind.CLASS),
                    functions=tuple(
                        s.name for s in analysis.symbols if s.kind in (SymbolKind.FUNCTION, SymbolKind.METHOD)
                    ),
                )
            )
        return CodeFacts(tuple(files), truncated=index.project.truncated)


class GitVersionControl:
    """:class:`VersionControl` over the Git capability's read-only repository probe."""

    def __init__(self, service: GitService) -> None:
        self._service = service

    async def probe(self, path: str) -> VersionControlInfo | None:
        try:
            repository = await self._service.repository(path)
        except GitError:
            return None
        return VersionControlInfo(
            root=repository.repository,
            branch=repository.branch,
            head=repository.head,
            detached=repository.detached,
        )
