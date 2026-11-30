"""Framework detection plug-ins.

A :class:`FrameworkDetector` *declares* what characterises a framework; the base class scores it:

* a **direct dependency** of the unit (``laravel/framework``): +0.6, and gives the version;
* each **marker** file or folder (``artisan``, ``manage.py``): +0.2, at most +0.4;
* an **application import** found by Code Intelligence (``fastapi.FastAPI``): +0.3.

A framework is reported when its confidence reaches 0.5, so it needs a declared dependency, or
several independent signals: a lone ``artisan`` file is not Laravel. Only *direct* dependencies
count: Laravel's Symfony components or NestJS's Express adapter do not make those frameworks.

Supporting a framework means writing one subclass (usually only class attributes) and adding it to
:func:`app.capabilities.project.frameworks.default_frameworks`. Detectors only look at a
:class:`UnitContext`; they never read files themselves.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import ClassVar

from app.capabilities.project.indexer import UnitContext
from app.capabilities.project.integrations import SourceFile
from app.capabilities.project.paths import relative_to
from app.capabilities.project.schemas import (
    ArchitectureStyle,
    Command,
    CommandPurpose,
    EntryPoint,
    EntryPointKind,
    Framework,
    FrameworkCategory,
    Module,
)

DEPENDENCY_WEIGHT = 0.6
MARKER_WEIGHT = 0.2
MAX_MARKER_SCORE = 0.4
IMPORT_WEIGHT = 0.3
THRESHOLD = 0.5
APPLICATION_VARIABLES = ("app", "application", "server")


@dataclass(frozen=True, slots=True)
class ConventionalEntry:
    """A file the framework uses as entry point (pattern relative to the unit)."""

    pattern: str
    kind: EntryPointKind
    command: str | None = None


class FrameworkDetector:
    name: ClassVar[str]
    category: ClassVar[FrameworkCategory]
    language: ClassVar[str]
    dependencies: ClassVar[tuple[str, ...]] = ()
    markers: ClassVar[tuple[str, ...]] = ()
    application_imports: ClassVar[tuple[str, ...]] = ()
    entry_points: ClassVar[tuple[ConventionalEntry, ...]] = ()
    config_files: ClassVar[tuple[str, ...]] = ()
    architecture: ClassVar[ArchitectureStyle | None] = None
    # Command templates; placeholders: {prefix} (e.g. "poetry run "), {module}, {variable}.
    commands: ClassVar[tuple[tuple[CommandPurpose, str], ...]] = ()
    application_command: ClassVar[str | None] = None  # run command of an application entry point

    # -- Detection -------------------------------------------------------------------------------

    def detect(self, unit: UnitContext) -> Framework | None:
        score = 0.0
        evidence: list[str] = []
        version: str | None = None
        for name in self.dependencies:
            dependency = unit.dependency(name)
            if dependency is not None:
                score += DEPENDENCY_WEIGHT
                version = dependency.constraint
                constraint = f" {dependency.constraint}" if dependency.constraint else ""
                evidence.append(f"dependency {dependency.name}{constraint} in {dependency.manifest}")
                break
        markers = [marker for marker in self.markers if unit.has(marker)]
        score += min(MAX_MARKER_SCORE, MARKER_WEIGHT * len(markers))
        evidence += [f"{unit.file(marker)} exists" for marker in markers]
        applications = self.application_files(unit)
        if applications:
            score += IMPORT_WEIGHT
            evidence += [f"{source.path} imports {target}" for source, target in applications[:3]]
        confidence = round(min(1.0, score), 2)
        if confidence < THRESHOLD:
            return None
        return Framework(
            name=self.name,
            category=self.category,
            language=self.language,
            version=version,
            unit=unit.path,
            confidence=confidence,
            evidence=evidence,
        )

    def application_files(self, unit: UnitContext) -> list[tuple[SourceFile, str]]:
        """Source files of the unit importing one of :attr:`application_imports`."""
        owned = set(unit.files)
        found: dict[str, tuple[SourceFile, str]] = {}
        for target in self.application_imports:
            for source in unit.code.importers(target, unit.path):
                if source.path in owned:
                    found.setdefault(source.path, (source, target))
        return [found[path] for path in sorted(found, key=_entry_rank)]

    # -- Resolution hooks (overridable) ---------------------------------------------------------

    def find_entry_points(self, unit: UnitContext) -> list[EntryPoint]:
        entries: list[EntryPoint] = []
        for convention in self.entry_points:
            for path in unit.find(convention.pattern):
                entries.append(
                    EntryPoint(
                        path=path,
                        kind=convention.kind,
                        unit=unit.path,
                        source=self.name,
                        command=self._format(convention.command, unit) if convention.command else None,
                        evidence=[f"{self.name} convention ({convention.pattern})"],
                    )
                )
        for source, target in self.application_files(unit):
            variable = next((v for v in APPLICATION_VARIABLES if v in source.variables), None)
            if variable is None:
                continue  # imports the framework but does not create the application here
            command = None
            if self.application_command:
                command = self._format(self.application_command, unit, source.path, variable)
            entries.append(
                EntryPoint(
                    path=source.path,
                    kind=EntryPointKind.WEB,
                    unit=unit.path,
                    source=self.name,
                    command=command,
                    evidence=[f"imports {target} and defines module variable {variable!r}"],
                )
            )
        return entries

    def find_modules(self, unit: UnitContext) -> list[Module]:
        return []

    def find_commands(self, unit: UnitContext, entry_points: Iterable[EntryPoint]) -> list[Command]:
        application = next(
            (e for e in entry_points if e.source == self.name and e.kind is EntryPointKind.WEB), None
        )
        module = _module(application.path, unit.path) if application else "main"
        return [
            Command(
                purpose=purpose,
                command=self._format(template, unit, module=module),
                unit=unit.path,
                source=f"{self.name} convention",
            )
            for purpose, template in self.commands
        ]

    # -- Helpers ---------------------------------------------------------------------------------

    def _format(
        self,
        template: str,
        unit: UnitContext,
        path: str | None = None,
        variable: str = "app",
        *,
        module: str = "",
    ) -> str:
        if path is not None:
            module = _module(path, unit.path)
        return template.format(prefix=unit.run_prefix, module=module, variable=variable)


def _module(path: str, unit: str) -> str:
    """Dotted module of a source file, relative to its unit: ``app/main.py`` -> ``app.main``."""
    relative = relative_to(path, unit)
    stem = relative.rsplit(".", 1)[0]
    return stem.removesuffix("/__init__").replace("/", ".")


def _entry_rank(path: str) -> tuple[int, int, str]:
    """Likely application files first: main/app/server modules, then shallow paths."""
    stem = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    preferred = 0 if stem in ("main", "app", "application", "server", "wsgi", "asgi", "api") else 1
    return preferred, path.count("/"), path


class FrameworkRegistry:
    def __init__(self, detectors: Iterable[FrameworkDetector] = ()) -> None:
        self._detectors: list[FrameworkDetector] = []
        for detector in detectors:
            self.register(detector)

    def register(self, detector: FrameworkDetector) -> None:
        if any(d.name == detector.name for d in self._detectors):
            raise ValueError(f"Framework {detector.name!r} is already registered")
        self._detectors.append(detector)

    @property
    def detectors(self) -> list[FrameworkDetector]:
        return list(self._detectors)

    def get(self, name: str) -> FrameworkDetector | None:
        return next((d for d in self._detectors if d.name == name), None)
