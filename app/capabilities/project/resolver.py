"""Resolution: how the parts of a project connect — dependencies, modules, entry points, commands.

Sources, by trust:

* what manifests *declare* (dependencies, ``main``/``bin``/console scripts, PSR-4 namespaces,
  workspace packages, scripts);
* what detected frameworks *imply* (``artisan``, ``manage.py``, Django apps, the FastAPI module
  found by Code Intelligence...);
* what containers *run* (``CMD``/``ENTRYPOINT`` of Dockerfiles);
* default commands of the detected tools (:mod:`rules`), used only when the project declares
  nothing for that purpose.
"""

import json
import re
from collections.abc import Iterable, Sequence

from app.capabilities.project.detector import ToolScan
from app.capabilities.project.frameworks import FrameworkRegistry
from app.capabilities.project.indexer import ProjectContext
from app.capabilities.project.rules import (
    DOCKERFILE_PATTERNS,
    MAKE_TARGET_PURPOSES,
    MAKEFILE_NAMES,
    TOOL_RULES,
)
from app.capabilities.project.schemas import (
    Command,
    CommandPurpose,
    Dependencies,
    DependencyScope,
    EntryPoint,
    EntryPointKind,
    Framework,
    InternalDependency,
    Module,
    ModuleKind,
    ToolCategory,
)

_DOCKER_INSTRUCTION = re.compile(r"^\s*(CMD|ENTRYPOINT)\s+(.+)$", re.IGNORECASE)
_MAKE_TARGET = re.compile(r"^([A-Za-z][\w.-]*)\s*:(?!=)")
_SCOPES = list(DependencyScope)  # runtime first, then development, peer, optional
_TEST_COMMANDS = {rule.name: rule.test_command for rule in TOOL_RULES if rule.test_command}


class ProjectResolver:
    def __init__(self, frameworks: FrameworkRegistry) -> None:
        self._frameworks = frameworks

    # -- Dependencies ----------------------------------------------------------------------------

    def dependencies(self, ctx: ProjectContext) -> Dependencies:
        external = [d for m in ctx.manifests for d in m.dependencies]
        unit_by_package = {m.name: m.unit for m in ctx.manifests if m.name}
        internal = sorted(
            {
                InternalDependency(source=d.unit, target=unit_by_package[d.name], name=d.name)
                for d in external
                if d.name in unit_by_package and unit_by_package[d.name] != d.unit
            },
            key=lambda i: (i.source, i.target),
        )
        internal_names = {(i.source, i.name) for i in internal}
        external = [d for d in external if (d.unit, d.name) not in internal_names]
        return Dependencies(
            external=sorted(
                external, key=lambda d: (d.unit, d.ecosystem, _SCOPES.index(d.scope), d.name.lower())
            ),
            internal=internal,
        )

    # -- Modules ---------------------------------------------------------------------------------

    def modules(
        self, ctx: ProjectContext, frameworks: Sequence[Framework], workspace_packages: Iterable[str]
    ) -> list[Module]:
        modules: dict[str, Module] = {}
        for manifest in ctx.manifests:
            for declared in manifest.modules:
                modules.setdefault(
                    declared.path,
                    Module(name=declared.name, path=declared.path, kind=declared.kind, unit=manifest.unit),
                )
        for unit_path in workspace_packages:
            unit = next(u for u in ctx.units if u.path == unit_path)
            modules.setdefault(
                unit.path,
                Module(name=unit.name, path=unit.path, kind=ModuleKind.WORKSPACE_PACKAGE, unit=unit.path),
            )
        for framework in frameworks:
            detector = self._frameworks.get(framework.name)
            unit = next(u for u in ctx.units if u.path == framework.unit)
            for module in detector.find_modules(unit) if detector else ():
                modules[module.path] = module  # the framework knows better (Django app vs package)
        return sorted(modules.values(), key=lambda m: (m.unit, m.path))

    # -- Entry points ----------------------------------------------------------------------------

    def entry_points(self, ctx: ProjectContext, frameworks: Sequence[Framework]) -> list[EntryPoint]:
        entries: dict[tuple[str, EntryPointKind], EntryPoint] = {}

        def add(entry: EntryPoint) -> None:
            entries.setdefault((entry.path, entry.kind), entry)

        for framework in frameworks:
            detector = self._frameworks.get(framework.name)
            unit = next(u for u in ctx.units if u.path == framework.unit)
            for entry in detector.find_entry_points(unit) if detector else ():
                add(entry)
        for manifest in ctx.manifests:
            for declared in manifest.entry_points:
                add(
                    EntryPoint(
                        path=declared.path or manifest.path,
                        kind=declared.kind,
                        unit=manifest.unit,
                        source=manifest.ecosystem,
                        command=declared.command,
                        evidence=[declared.evidence],
                    )
                )
        for dockerfile in self._dockerfiles(ctx):
            command = self._container_command(ctx, dockerfile)
            if command:
                add(
                    EntryPoint(
                        path=dockerfile,
                        kind=EntryPointKind.CONTAINER,
                        unit=ctx.unit_of(dockerfile).path,
                        source="Docker",
                        command=command,
                        evidence=[f"CMD/ENTRYPOINT in {dockerfile}"],
                    )
                )
        return sorted(entries.values(), key=lambda e: (e.unit, e.kind, e.path))

    # -- Commands --------------------------------------------------------------------------------

    def commands(
        self,
        ctx: ProjectContext,
        frameworks: Sequence[Framework],
        entry_points: Sequence[EntryPoint],
        tools: ToolScan,
    ) -> list[Command]:
        """Declared commands first; framework and tool defaults only fill purposes left empty."""
        declared = [c for m in ctx.manifests for c in m.commands]
        declared += self._make_targets(ctx)
        covered = {(c.unit, c.purpose) for c in declared}
        defaults: list[Command] = []
        for framework in frameworks:
            detector = self._frameworks.get(framework.name)
            unit = next(u for u in ctx.units if u.path == framework.unit)
            defaults += detector.find_commands(unit, entry_points) if detector else []
        for test_framework in tools.named(ToolCategory.TEST_FRAMEWORK):
            default = _TEST_COMMANDS.get(test_framework.name)
            if default is None:
                continue
            for unit_path in test_framework.units:
                unit = next(u for u in ctx.units if u.path == unit_path)
                defaults.append(
                    Command(
                        purpose=CommandPurpose.TEST,
                        command=default.format(prefix=unit.run_prefix),
                        unit=unit_path,
                        source=f"{test_framework.name} default",
                    )
                )
        commands = list(declared)
        filled: set[tuple[str, CommandPurpose]] = set()
        for command in defaults:
            key = (command.unit, command.purpose)
            if key not in covered and key not in filled:
                commands.append(command)
                filled.add(key)
        unique = {(c.unit, c.purpose, c.command): c for c in commands}
        return sorted(
            unique.values(), key=lambda c: (c.unit, list(CommandPurpose).index(c.purpose), c.command)
        )

    # -- Internals -------------------------------------------------------------------------------

    def _dockerfiles(self, ctx: ProjectContext) -> list[str]:
        return sorted({p for pattern in DOCKERFILE_PATTERNS for p in ctx.index.glob(pattern)})

    def _container_command(self, ctx: ProjectContext, dockerfile: str) -> str | None:
        found: dict[str, str] = {}
        for line in (ctx.reader.text(dockerfile) or "").splitlines():
            match = _DOCKER_INSTRUCTION.match(line)
            if match:
                found[match.group(1).upper()] = _exec_form(match.group(2).strip())
        parts = [found[k] for k in ("ENTRYPOINT", "CMD") if k in found]
        return " ".join(parts) or None

    def _make_targets(self, ctx: ProjectContext) -> list[Command]:
        commands = []
        for unit in ctx.units:
            makefile = next((unit.file(n) for n in MAKEFILE_NAMES if unit.has(n)), None)
            if makefile is None:
                continue
            for line in (ctx.reader.text(makefile) or "").splitlines():
                match = _MAKE_TARGET.match(line)
                purpose = MAKE_TARGET_PURPOSES.get(match.group(1)) if match else None
                if match and purpose is not None:
                    commands.append(
                        Command(
                            purpose=purpose, command=f"make {match.group(1)}", unit=unit.path, source=makefile
                        )
                    )
        return commands


def _exec_form(value: str) -> str:
    """``["uvicorn", "app:app"]`` -> ``uvicorn app:app``; shell form is kept as written."""
    if value.startswith("["):
        try:
            parts = json.loads(value)
        except json.JSONDecodeError:
            return value
        if isinstance(parts, list):
            return " ".join(str(p) for p in parts)
    return value
