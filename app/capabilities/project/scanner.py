"""Scanning: find the project root, walk the tree and read the small files that describe it.

Everything goes through :class:`FilesystemService`, so the workspace rules apply unchanged: paths
stay inside the workspace, secret files are invisible, symlinks are never followed and the
workspace's ignored folders (``.git``, ``.venv``, ``node_modules``...) are not entered. On top of
that the scanner skips vendored and generated folders (``vendor``, ``dist``, ``build``...) and stops
at a file budget, saying so (``truncated``).

:class:`FileReader` reads *key files* (manifests, configuration) at most once per analysis,
parses them (JSON, TOML, YAML, INI) and turns every problem into a warning: a malformed
``package.json`` never stops an analysis.
"""

import configparser
import hashlib
import json
import tomllib
from collections import deque
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from typing import Any

import yaml

from app.capabilities.filesystem import FilesystemService, Operation
from app.capabilities.filesystem.exceptions import FileNotFound, FilesystemError
from app.capabilities.project.exceptions import InvalidProject
from app.capabilities.project.paths import IgnoreRules, basename, join, parent, relative_to
from app.capabilities.project.rules import IGNORE_FILE


@dataclass(frozen=True, slots=True)
class ScanPolicy:
    max_files: int = 20_000
    ignored_patterns: tuple[str, ...] = ()
    max_key_file_bytes: int = 262_144


@dataclass(frozen=True, slots=True)
class ScannedFile:
    path: str
    size: int


@dataclass(frozen=True)
class ProjectScan:
    root: str
    files: tuple[ScannedFile, ...]
    directories: tuple[str, ...]
    skipped: tuple[str, ...] = ()  # vendored / generated / ignored folders not entered
    truncated: bool = False
    warnings: tuple[str, ...] = ()


class ProjectScanner:
    def __init__(self, files: FilesystemService, policy: ScanPolicy) -> None:
        self._files = files
        self._policy = policy

    @property
    def policy(self) -> ScanPolicy:
        return self._policy

    def directory(self, path: str) -> str:
        """Workspace-relative form of ``path``; raises ``InvalidProject`` unless it is a folder."""
        try:
            return self._files.list_directory(path).path
        except FilesystemError as exc:
            raise InvalidProject(f"{path!r} is not a project folder: {exc}") from exc

    def folder_name(self, path: str) -> str:
        """Real name of a folder (the workspace root has no name in relative form)."""
        return self._files.validator.resolve(path, Operation.LIST).absolute.name or "project"

    def find_root(self, path: str, markers: frozenset[str]) -> str:
        """Nearest folder from ``path`` up to the workspace root that contains one of ``markers``
        (exact file or folder names); ``path`` itself when none does."""
        start = self.directory(path)
        current: str | None = start
        while current is not None:
            try:
                names = {basename(e.path) for e in self._files.list_directory(current).entries}
            except FilesystemError:
                names = set()
            if names & markers:
                return current
            current = parent(current)
        return start

    def scan(self, root: str) -> ProjectScan:
        """Breadth-first walk of ``root``: closest files first, so a partial scan keeps the most
        descriptive ones (manifests and configuration live near the top)."""
        files: list[ScannedFile] = []
        directories: list[str] = []
        skipped: list[str] = []
        warnings: list[str] = []
        truncated = False
        ignore = self._ignore_rules(root, warnings)
        pending = deque([root])
        while pending and not truncated:
            current = pending.popleft()
            try:
                listing = self._files.list_directory(current)
            except FilesystemError as exc:
                warnings.append(f"Cannot list {current!r}: {exc}")
                continue
            if listing.truncated:
                warnings.append(f"{current!r} has too many entries; only part of it was scanned")
                truncated = True
            for entry in listing.entries:
                if entry.type == "file":
                    if ignore.ignores(relative_to(entry.path, root), is_dir=False):
                        continue
                    if len(files) == self._policy.max_files:
                        truncated = True
                        break
                    files.append(ScannedFile(entry.path, entry.size or 0))
                elif entry.type == "directory":
                    if self._skipped(entry.path) or ignore.ignores(
                        relative_to(entry.path, root), is_dir=True
                    ):
                        skipped.append(entry.path)
                    else:
                        directories.append(entry.path)
                        pending.append(entry.path)
        if truncated:
            warnings.append(
                f"Scan stopped at {len(files)} files (PROJECT_MAX_FILES={self._policy.max_files}): "
                "the model describes part of the project"
            )
        return ProjectScan(
            root=root,
            files=tuple(sorted(files, key=lambda f: f.path)),
            directories=tuple(sorted(directories)),
            skipped=tuple(sorted(skipped)),
            truncated=truncated,
            warnings=tuple(warnings),
        )

    def reader(self, scan: ProjectScan) -> "FileReader":
        return FileReader(self._files, scan, max_bytes=self._policy.max_key_file_bytes)

    def _ignore_rules(self, root: str, warnings: list[str]) -> IgnoreRules:
        """The root ignore file of the project: generated and local files are not the project."""
        path = join(root, IGNORE_FILE)
        try:
            return IgnoreRules(self._files.read_file(path).content)
        except FileNotFound:
            return IgnoreRules()
        except FilesystemError as exc:
            warnings.append(f"Cannot read {path!r}, ignore rules not applied: {exc}")
            return IgnoreRules()

    def _skipped(self, path: str) -> bool:
        name = basename(path)
        return self._files.validator.is_ignored(path) or any(
            fnmatchcase(name, pattern) for pattern in self._policy.ignored_patterns
        )


_MISSING = object()


@dataclass
class FileReader:
    """Reads and parses project files once; problems become :attr:`warnings`."""

    files: FilesystemService
    scan: ProjectScan
    max_bytes: int
    warnings: list[str] = field(default_factory=list)
    digests: dict[str, str] = field(default_factory=dict)
    _texts: dict[str, str | None] = field(default_factory=dict)
    _data: dict[str, Any] = field(default_factory=dict)
    _sizes: dict[str, int] = field(init=False)

    def __post_init__(self) -> None:
        self._sizes = {f.path: f.size for f in self.scan.files}

    def text(self, path: str) -> str | None:
        """Content of a scanned file, or None (absent, too large, binary, unreadable: warned)."""
        if path in self._texts:
            return self._texts[path]
        content: str | None = None
        size = self._sizes.get(path)
        if size is None:
            pass  # not part of the scan (absent, secret or skipped): nothing to read
        elif size > self.max_bytes:
            self._warn(f"{path!r} skipped: {size} bytes exceeds PROJECT_MAX_KEY_FILE_BYTES={self.max_bytes}")
        else:
            try:
                content = self.files.read_file(path).content
            except FilesystemError as exc:
                self._warn(f"Cannot read {path!r}: {exc}")
        if content is not None:
            self.digests[path] = hashlib.sha256(content.encode("utf-8")).hexdigest()
        self._texts[path] = content
        return content

    def data(self, path: str, fmt: str | None = None) -> Any:
        """Parsed content of a JSON, TOML, YAML or INI file, chosen by its name unless ``fmt``
        (``"toml"``...) is given; None on failure."""
        cached = self._data.get(path, _MISSING)
        if cached is not _MISSING:
            return cached
        text = self.text(path)
        value: Any = None
        if text is not None:
            try:
                value = _parse(f"x.{fmt}" if fmt else basename(path), text)
            except (ValueError, yaml.YAMLError, configparser.Error) as exc:
                reason = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
                self._warn(f"{path!r} is malformed and was ignored: {reason}")
        self._data[path] = value
        return value

    def yaml_documents(self, path: str) -> list[Any]:
        """Every document of a multi-document YAML file (Kubernetes manifests)."""
        text = self.text(path)
        if text is None:
            return []
        try:
            return [doc for doc in yaml.safe_load_all(text) if doc is not None]
        except yaml.YAMLError as exc:
            self._warn(f"{path!r} is malformed and was ignored: {str(exc).splitlines()[0]}")
            return []

    def _warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)


def _parse(name: str, text: str) -> Any:
    lowered = name.lower()
    if lowered.endswith(".toml"):
        return tomllib.loads(text)
    if lowered.endswith((".yml", ".yaml")):
        return yaml.safe_load(text)
    if lowered.endswith((".cfg", ".ini")) or lowered in (".editorconfig", ".flake8", "pylintrc", ".pylintrc"):
        return _ini(text)
    if lowered.endswith((".json", ".jsonc")) or lowered in (".prettierrc", ".eslintrc", ".babelrc"):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            if lowered.startswith("."):  # rc files may be YAML
                return yaml.safe_load(text)
            raise
    return None


def _ini(text: str) -> dict[str, dict[str, str]]:
    """Sections as dictionaries; keys before the first section go to ``""`` (``.editorconfig``)."""
    parser = configparser.ConfigParser(interpolation=None, strict=False, default_section="\x00")
    parser.optionxform = str  # type: ignore[assignment, method-assign]
    parser.read_string(f"[{_ROOT_SECTION}]\n" + text)
    return {("" if s == _ROOT_SECTION else s): dict(parser.items(s)) for s in parser.sections()}


_ROOT_SECTION = "\x01root"
