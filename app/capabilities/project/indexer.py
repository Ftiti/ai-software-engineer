"""Reusable indexes over one scan: files by name and folder, project units and their manifests.

* :class:`ProjectIndex` answers file questions in O(1) or one pass (exists, by name, by pattern).
* A **unit** is the project root or any scanned folder holding a manifest of a registered ecosystem;
  every file belongs to its deepest enclosing unit, so a monorepo's packages never mix.
* :class:`UnitContext` is everything a detector may look at for one unit; detectors never read
  files themselves, they go through the context (and its :class:`FileReader`).
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from app.capabilities.project.ecosystems import EcosystemRegistry, Manifest
from app.capabilities.project.integrations import CodeFacts
from app.capabilities.project.paths import basename, is_under, join, matches, parent, relative_to
from app.capabilities.project.scanner import FileReader, ProjectScan
from app.capabilities.project.schemas import Dependency


def lookup(data: Any, key: str) -> Any:
    """Value at a dotted ``key`` in parsed data (``"tool.ruff.line-length"``); ``key=value`` checks
    the value contains ``value`` and returns True/None. INI sections are top-level keys."""
    key, _, expected = key.partition("=")
    value = data
    if isinstance(value, dict) and key in value:  # INI section names may contain dots
        value = value[key]
    else:
        for part in key.split("."):
            if not isinstance(value, dict) or part not in value:
                return None
            value = value[part]
    if expected:
        return True if expected in str(value) else None
    return value


class ProjectIndex:
    def __init__(self, scan: ProjectScan) -> None:
        self.scan = scan
        self.root = scan.root
        self.sizes: dict[str, int] = {f.path: f.size for f in scan.files}
        self.directories: frozenset[str] = frozenset(scan.directories) | {scan.root}
        self._by_name: dict[str, list[str]] = defaultdict(list)
        for path in self.sizes:
            self._by_name[basename(path)].append(path)

    @property
    def files(self) -> list[str]:
        return list(self.sizes)

    def exists(self, path: str) -> bool:
        return path in self.sizes

    def is_directory(self, path: str) -> bool:
        return path in self.directories

    def named(self, name: str) -> list[str]:
        return sorted(self._by_name.get(name, ()))

    def glob(self, pattern: str, base: str | None = None, files: Iterable[str] | None = None) -> list[str]:
        """Files matching ``pattern`` relative to ``base`` (default: the project root)."""
        base = self.root if base is None else base
        candidates = self.sizes if files is None else files
        return sorted(f for f in candidates if is_under(f, base) and matches(relative_to(f, base), pattern))


@dataclass
class UnitContext:
    """One project unit, as seen by detectors and resolvers."""

    path: str
    name: str
    manifests: list[Manifest]
    files: list[str]  # files owned by the unit (not by a nested unit), workspace paths
    directories: list[str]  # folders owned by the unit
    index: ProjectIndex
    reader: FileReader
    code: CodeFacts

    def file(self, relative: str) -> str:
        """Workspace path of a unit-relative path."""
        return join(self.path, relative)

    def has(self, relative: str) -> bool:
        """A file or folder exists at this unit-relative path (pattern allowed)."""
        target = self.file(relative)
        if any(c in relative for c in "*?["):
            return bool(self.find(relative)) or any(
                matches(relative_to(d, self.path), relative) for d in self.directories
            )
        return self.index.exists(target) or self.index.is_directory(target)

    def find(self, pattern: str) -> list[str]:
        return self.index.glob(pattern, self.path, self.files)

    def dependency(self, name: str) -> Dependency | None:
        """A *direct* dependency of the unit, whatever its ecosystem."""
        for manifest in self.manifests:
            found = manifest.dependency(name)
            if found is not None:
                return found
        return None

    def config(self, relative: str, key: str) -> Any:
        """Value of ``key`` in a unit configuration file; None when absent."""
        path = self.file(relative)
        if not self.index.exists(path):
            return None
        return lookup(self.reader.data(path), key)

    @property
    def ecosystems(self) -> list[str]:
        return [m.ecosystem for m in self.manifests]

    @property
    def run_prefix(self) -> str:
        return next((m.run_prefix for m in self.manifests if m.run_prefix), "")


@dataclass
class ProjectContext:
    scan: ProjectScan
    index: ProjectIndex
    reader: FileReader
    code: CodeFacts
    units: list[UnitContext]
    warnings: list[str] = field(default_factory=list)

    @property
    def root(self) -> UnitContext:
        return self.units[0]

    @property
    def manifests(self) -> list[Manifest]:
        return [m for unit in self.units for m in unit.manifests]

    def unit_of(self, path: str) -> UnitContext:
        return max((u for u in self.units if is_under(path, u.path)), key=lambda u: len(u.path))


class ProjectIndexer:
    """Builds the :class:`ProjectContext` of a scan: index, units, manifests."""

    def __init__(self, ecosystems: EcosystemRegistry) -> None:
        self._ecosystems = ecosystems

    @property
    def ecosystems(self) -> EcosystemRegistry:
        return self._ecosystems

    def build(self, scan: ProjectScan, reader: FileReader, code: CodeFacts) -> ProjectContext:
        index = ProjectIndex(scan)
        unit_paths = {scan.root} | {
            folder
            for path in index.files
            if self._ecosystems.is_manifest(basename(path)) and (folder := parent(path) or ".") is not None
        }
        if scan.root != ".":
            unit_paths = {u for u in unit_paths if is_under(u, scan.root)}
        ordered = sorted(unit_paths, key=lambda u: (u != scan.root, u))

        owned_files: dict[str, list[str]] = defaultdict(list)
        for path in index.files:
            owned_files[_owner(path, ordered)].append(path)
        owned_dirs: dict[str, list[str]] = defaultdict(list)
        for folder in scan.directories:
            owner = _owner(folder, ordered, include_self=False)
            if folder not in unit_paths:
                owned_dirs[owner].append(folder)

        units = []
        for path in ordered:
            files = owned_files[path]
            manifests = [
                m for e in self._ecosystems.ecosystems if (m := e.parse(path, files, reader)) is not None
            ]
            name = next((m.name for m in manifests if m.name), None) or (
                basename(path) if path != "." else "."
            )
            units.append(
                UnitContext(
                    path=path,
                    name=name,
                    manifests=manifests,
                    files=files,
                    directories=owned_dirs[path],
                    index=index,
                    reader=reader,
                    code=code,
                )
            )
        return ProjectContext(scan=scan, index=index, reader=reader, code=code, units=units)


def _owner(path: str, units: list[str], *, include_self: bool = True) -> str:
    """Deepest unit containing ``path`` (``units[0]`` is the root, which contains everything)."""
    candidates = [u for u in units if is_under(path, u) and (include_self or path != u)]
    return max(candidates, key=lambda u: -1 if u == "." else len(u)) if candidates else units[0]
