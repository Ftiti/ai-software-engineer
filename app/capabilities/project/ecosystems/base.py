"""Package ecosystems: the only place that knows manifest formats (package.json, composer.json...).

An :class:`Ecosystem` turns the manifest files of one project unit into a neutral :class:`Manifest`:
dependencies, scripts, workspaces, declared entry points and modules, package manager and the
commands it implies. The pipeline only sees manifests, so supporting a new ecosystem means writing
one subclass and registering it in :func:`app.capabilities.project.ecosystems.default_ecosystems`.
"""

from abc import ABC, abstractmethod
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from fnmatch import fnmatchcase

from app.capabilities.project.paths import basename
from app.capabilities.project.scanner import FileReader
from app.capabilities.project.schemas import (
    Command,
    CommandPurpose,
    Dependency,
    DependencyScope,
    EntryPointKind,
    ModuleKind,
)


@dataclass(frozen=True, slots=True)
class DeclaredEntryPoint:
    path: str | None  # workspace path of the file, when known
    kind: EntryPointKind
    evidence: str
    command: str | None = None


@dataclass(frozen=True, slots=True)
class DeclaredModule:
    name: str
    path: str
    kind: ModuleKind


@dataclass
class Manifest:
    """What one ecosystem declares for one unit (possibly merged from several files)."""

    ecosystem: str
    unit: str
    files: list[str]  # manifest files, workspace paths; the first is the main one
    name: str | None = None
    package_manager: str | None = None
    dependencies: list[Dependency] = field(default_factory=list)
    scripts: dict[str, str] = field(default_factory=dict)
    workspaces: list[str] = field(default_factory=list)  # globs relative to the unit
    workspace_tool: str | None = None
    entry_points: list[DeclaredEntryPoint] = field(default_factory=list)
    modules: list[DeclaredModule] = field(default_factory=list)
    commands: list[Command] = field(default_factory=list)
    run_prefix: str = ""  # prefix running a tool in the unit's environment, e.g. "poetry run "
    library: bool = False  # declares itself as a distributable package

    @property
    def path(self) -> str:
        return self.files[0]

    def dependency(self, name: str) -> Dependency | None:
        wanted = name.lower()
        return next((d for d in self.dependencies if d.name.lower() == wanted), None)

    def add_dependency(
        self, name: str, constraint: str | None, scope: DependencyScope, manifest: str
    ) -> None:
        name = name.strip()
        if name and self.dependency(name) is None:
            constraint = (constraint or "").strip() or None
            self.dependencies.append(
                Dependency(
                    name=name,
                    constraint=constraint,
                    scope=scope,
                    ecosystem=self.ecosystem,
                    unit=self.unit,
                    manifest=manifest,
                )
            )

    def add_command(self, purpose: CommandPurpose, command: str, source: str) -> None:
        self.commands.append(Command(purpose=purpose, command=command, unit=self.unit, source=source))


class Ecosystem(ABC):
    name: str
    manifest_files: tuple[str, ...]  # file-name patterns that make a folder a unit of this ecosystem

    def owns(self, file_name: str) -> bool:
        return any(fnmatchcase(file_name, pattern) for pattern in self.manifest_files)

    @abstractmethod
    def parse(self, unit: str, files: Sequence[str], reader: FileReader) -> Manifest | None:
        """Read this ecosystem's manifests among ``files`` (workspace paths of the files the unit
        owns). Return None when the unit has none. Malformed files are left to the reader's
        warnings; whatever could be read is returned."""

    # -- Helpers for subclasses ------------------------------------------------------------------

    @staticmethod
    def in_unit(unit: str, files: Iterable[str], *names: str) -> list[str]:
        """Files directly in the unit folder whose name matches one of ``names`` (patterns)."""
        prefix = "" if unit == "." else f"{unit}/"
        return sorted(
            f
            for f in files
            if f.startswith(prefix)
            and "/" not in f[len(prefix) :]
            and any(fnmatchcase(basename(f), n) for n in names)
        )


class EcosystemRegistry:
    def __init__(self, ecosystems: Iterable[Ecosystem] = ()) -> None:
        self._ecosystems: list[Ecosystem] = []
        for ecosystem in ecosystems:
            self.register(ecosystem)

    def register(self, ecosystem: Ecosystem) -> None:
        if any(e.name == ecosystem.name for e in self._ecosystems):
            raise ValueError(f"Ecosystem {ecosystem.name!r} is already registered")
        self._ecosystems.append(ecosystem)

    @property
    def ecosystems(self) -> list[Ecosystem]:
        return list(self._ecosystems)

    def is_manifest(self, file_name: str) -> bool:
        return any(e.owns(file_name) for e in self._ecosystems)

    def manifest_names(self) -> frozenset[str]:
        """Exact manifest file names (patterns without wildcards), used as project-root markers."""
        return frozenset(
            p for e in self._ecosystems for p in e.manifest_files if not any(c in p for c in "*?[")
        )
