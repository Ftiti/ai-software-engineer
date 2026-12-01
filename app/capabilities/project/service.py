"""Business API of the project understanding engine.

Every request takes a cheap snapshot of the project (root, scan, key files) and serves the cached
model while the snapshot's fingerprint is unchanged; otherwise the analysis runs again. Version
control information is asked fresh every time (a branch switch changes no file), so it is never
cached. The synchronous pipeline runs in a worker thread: the event loop is never blocked.

:meth:`ProjectService.model` is the in-process contract for future agents (planner, architect,
coder, tester, reviewer); the other methods are the slices exposed as tools.
"""

import asyncio

from app.capabilities.project.analyzer import ProjectAnalyzer, Snapshot
from app.capabilities.project.cache import ProjectCache
from app.capabilities.project.integrations import VersionControl
from app.capabilities.project.schemas import (
    ArchitectureReport,
    DependencyReport,
    DependencyScope,
    EntryPointReport,
    FrameworkReport,
    LanguageReport,
    ProjectFile,
    ProjectFiles,
    ProjectModel,
    SummaryReport,
    UnitLanguages,
)


class ProjectService:
    def __init__(
        self, analyzer: ProjectAnalyzer, cache: ProjectCache, version_control: VersionControl | None = None
    ) -> None:
        self._analyzer = analyzer
        self._cache = cache
        self._version_control = version_control

    async def model(self, path: str = ".", *, refresh: bool = False) -> ProjectModel:
        """The Project Model of the project containing ``path``. Raises ``InvalidProject``."""
        model, _ = await asyncio.to_thread(self._analyze, path, refresh)
        vcs = await self._version_control.probe(model.project.root) if self._version_control else None
        return model.model_copy(update={"vcs": vcs})

    async def languages(self, path: str = ".", *, refresh: bool = False) -> LanguageReport:
        model = await self.model(path, refresh=refresh)
        return LanguageReport(
            root=model.project.root,
            primary_language=model.project.primary_language,
            languages=model.languages,
            units=[
                UnitLanguages(path=u.path, primary_language=u.primary_language, languages=u.languages)
                for u in model.units
            ],
        )

    async def frameworks(self, path: str = ".", *, refresh: bool = False) -> FrameworkReport:
        model = await self.model(path, refresh=refresh)
        return FrameworkReport(
            root=model.project.root, project_type=model.project.type, frameworks=model.frameworks
        )

    async def architecture(self, path: str = ".", *, refresh: bool = False) -> ArchitectureReport:
        model = await self.model(path, refresh=refresh)
        return ArchitectureReport(
            root=model.project.root, architecture=model.architecture, units=model.units, modules=model.modules
        )

    async def dependencies(
        self, path: str = ".", *, refresh: bool = False, include_dev: bool = True, unit: str | None = None
    ) -> DependencyReport:
        model = await self.model(path, refresh=refresh)
        selected = [
            d
            for d in model.dependencies.external
            if (include_dev or d.scope is not DependencyScope.DEVELOPMENT)
            and (unit is None or d.unit == unit)
        ]
        internal = [i for i in model.dependencies.internal if unit is None or unit in (i.source, i.target)]
        return DependencyReport(
            root=model.project.root,
            package_managers=model.build.package_managers,
            dependencies=selected,
            internal=internal,
            total=len(selected),
        )

    async def entry_points(self, path: str = ".", *, refresh: bool = False) -> EntryPointReport:
        model = await self.model(path, refresh=refresh)
        return EntryPointReport(
            root=model.project.root, entry_points=model.entry_points, commands=model.build.commands
        )

    async def summary(self, path: str = ".", *, refresh: bool = False) -> SummaryReport:
        model = await self.model(path, refresh=refresh)
        return SummaryReport(
            root=model.project.root,
            summary=self._analyzer.summarize(model),
            type=model.project.type,
            primary_language=model.project.primary_language,
            frameworks=[f.name for f in model.frameworks],
            package_managers=[d.name for d in model.build.package_managers],
            test_frameworks=[d.name for d in model.tests.frameworks],
            commands=model.build.commands,
        )

    async def files(self, path: str = ".") -> ProjectFiles:
        """The project's files as the engine sees them (workspace rules, ``.gitignore``, vendored
        folders skipped) and its units: for capabilities that read the whole project (knowledge)."""
        model, snapshot = await asyncio.to_thread(self._analyze, path, False)
        return ProjectFiles(
            root=model.project.root,
            files=[ProjectFile(path=f.path, size=f.size) for f in snapshot.scan.files],
            units=[u.path for u in model.units],
            truncated=snapshot.scan.truncated,
        )

    def _analyze(self, path: str, refresh: bool) -> tuple[ProjectModel, Snapshot]:
        snapshot = self._analyzer.snapshot(path)
        if not refresh:
            cached = self._cache.get(snapshot.root, snapshot.fingerprint)
            if cached is not None:
                return cached, snapshot
        model = self._analyzer.analyze(snapshot)
        self._cache.put(snapshot.root, snapshot.fingerprint, model)
        return model, snapshot
