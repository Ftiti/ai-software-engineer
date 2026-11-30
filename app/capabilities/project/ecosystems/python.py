"""Python: ``pyproject.toml`` (PEP 621, Poetry, PDM, uv), ``requirements*.txt``, ``Pipfile``,
``setup.py`` / ``setup.cfg``; package managers pip, Poetry, uv, PDM and Pipenv."""

import re
from collections.abc import Sequence
from typing import Any

from app.capabilities.project.ecosystems.base import DeclaredEntryPoint, DeclaredModule, Ecosystem, Manifest
from app.capabilities.project.paths import basename, join, parent
from app.capabilities.project.scanner import FileReader
from app.capabilities.project.schemas import CommandPurpose, DependencyScope, EntryPointKind, ModuleKind

_REQUIREMENT = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*([^;#]*)")
_DEV_HINTS = ("dev", "test", "lint", "doc", "ci")
_PACKAGE_FILES = ("__init__.py",)
_NOT_PACKAGES = frozenset({"tests", "test", "docs", "scripts", "migrations"})


class PythonEcosystem(Ecosystem):
    name = "python"
    manifest_files = ("pyproject.toml", "requirements*.txt", "Pipfile", "setup.py", "setup.cfg")

    def parse(self, unit: str, files: Sequence[str], reader: FileReader) -> Manifest | None:
        found = self.in_unit(unit, files, *self.manifest_files)
        requirement_dir = [f for f in files if parent(f) == join(unit, "requirements") and f.endswith(".txt")]
        if not found and not requirement_dir:
            return None
        ordered = sorted(found, key=lambda f: self.manifest_files.index(_pattern_of(basename(f))))
        manifest = Manifest(ecosystem=self.name, unit=unit, files=ordered + sorted(requirement_dir))

        pyproject = join(unit, "pyproject.toml")
        data = reader.data(pyproject) if pyproject in found else None
        project: dict[str, Any] = data if isinstance(data, dict) else {}
        tool = _dict(project.get("tool"))
        self._pyproject(manifest, pyproject, project, tool)
        for requirements in [f for f in ordered if basename(f).startswith("requirements")] + requirement_dir:
            self._requirements(manifest, requirements, reader)
        pipfile = join(unit, "Pipfile")
        if pipfile in found:
            self._pipfile(manifest, pipfile, reader)

        manifest.package_manager = _package_manager(unit, files, found, tool)
        manifest.run_prefix = {
            "poetry": "poetry run ",
            "uv": "uv run ",
            "pdm": "pdm run ",
            "pipenv": "pipenv run ",
        }.get(manifest.package_manager, "")
        manifest.library = "build-system" in project or join(unit, "setup.py") in found
        manifest.modules = _packages(unit, files)
        manifest.entry_points += _main_modules(unit, files)
        manifest.add_command(
            CommandPurpose.INSTALL, _install(manifest, found, requirement_dir), manifest.path
        )
        return manifest

    def _pyproject(self, manifest: Manifest, path: str, data: dict[str, Any], tool: dict[str, Any]) -> None:
        project = _dict(data.get("project"))
        poetry = _dict(tool.get("poetry"))
        manifest.name = _str(project.get("name")) or _str(poetry.get("name"))
        for requirement in _list(project.get("dependencies")):
            _add_requirement(manifest, requirement, DependencyScope.RUNTIME, path)
        for group, requirements in _dict(project.get("optional-dependencies")).items():
            scope = DependencyScope.DEVELOPMENT if _is_dev(group) else DependencyScope.OPTIONAL
            for requirement in _list(requirements):
                _add_requirement(manifest, requirement, scope, path)
        for groups in (
            _dict(data.get("dependency-groups")),
            _dict(_dict(tool.get("pdm")).get("dev-dependencies")),
        ):
            for requirements in groups.values():
                for requirement in _list(requirements):
                    _add_requirement(manifest, requirement, DependencyScope.DEVELOPMENT, path)
        for requirement in _list(_dict(tool.get("uv")).get("dev-dependencies")):
            _add_requirement(manifest, requirement, DependencyScope.DEVELOPMENT, path)
        for name, spec in _dict(poetry.get("dependencies")).items():
            if name.lower() != "python":
                manifest.add_dependency(name, _poetry_constraint(spec), DependencyScope.RUNTIME, path)
        dev_groups = [_dict(poetry.get("dev-dependencies"))] + [
            _dict(_dict(g).get("dependencies")) for g in _dict(poetry.get("group")).values()
        ]
        for dev_group in dev_groups:
            for dev_name, dev_spec in dev_group.items():
                constraint = _poetry_constraint(dev_spec)
                manifest.add_dependency(dev_name, constraint, DependencyScope.DEVELOPMENT, path)

        scripts = {**_dict(poetry.get("scripts")), **_dict(project.get("scripts"))}
        for command, target in sorted(scripts.items()):
            manifest.entry_points.append(
                DeclaredEntryPoint(
                    None, EntryPointKind.CLI, f"script {command!r} -> {target} in {path}", command
                )
            )
        members = _list(_dict(_dict(tool.get("uv")).get("workspace")).get("members"))
        if members:
            manifest.workspaces = sorted(members)
            manifest.workspace_tool = "uv workspaces"

    def _requirements(self, manifest: Manifest, path: str, reader: FileReader) -> None:
        dev = any(hint in basename(path).lower() for hint in _DEV_HINTS)
        scope = DependencyScope.DEVELOPMENT if dev else DependencyScope.RUNTIME
        for line in (reader.text(path) or "").splitlines():
            line = line.strip()
            if line and not line.startswith(("#", "-", "http:", "https:", "git+")):
                _add_requirement(manifest, line, scope, path)

    def _pipfile(self, manifest: Manifest, path: str, reader: FileReader) -> None:
        data = reader.data(path, fmt="toml")  # Pipfile is TOML without the extension
        pipfile = data if isinstance(data, dict) else {}
        for key, scope in (
            ("packages", DependencyScope.RUNTIME),
            ("dev-packages", DependencyScope.DEVELOPMENT),
        ):
            for name, spec in _dict(pipfile.get(key)).items():
                manifest.add_dependency(name, _poetry_constraint(spec), scope, path)


def _pattern_of(name: str) -> str:
    return "requirements*.txt" if name.startswith("requirements") else name


def _package_manager(unit: str, files: Sequence[str], found: list[str], tool: dict[str, Any]) -> str:
    present = {basename(f) for f in Ecosystem.in_unit(unit, files, "*.lock")} | {basename(f) for f in found}
    if "poetry.lock" in present or "poetry" in tool:
        return "poetry"
    if "uv.lock" in present or "uv" in tool:
        return "uv"
    if "pdm.lock" in present or "pdm" in tool:
        return "pdm"
    if "Pipfile" in present or "Pipfile.lock" in present:
        return "pipenv"
    return "pip"


def _install(manifest: Manifest, found: list[str], requirement_dir: list[str]) -> str:
    manager = manifest.package_manager
    if manager == "uv":
        return "uv sync"
    if manager in ("poetry", "pdm", "pipenv"):
        return f"{manager} install"
    requirements = [f for f in found if basename(f) == "requirements.txt"] or requirement_dir
    if requirements:
        return f"pip install -r {basename(requirements[0]) if requirements[0] in found else requirements[0]}"
    return "pip install -e ."


def _packages(unit: str, files: Sequence[str]) -> list[DeclaredModule]:
    """Top-level packages: folders with ``__init__.py`` whose parent is not a package."""
    package_dirs = {parent(f) for f in files if basename(f) in _PACKAGE_FILES}
    modules = []
    for folder in sorted(d for d in package_dirs if d is not None):
        if parent(folder) in package_dirs or basename(folder) in _NOT_PACKAGES or folder == unit:
            continue
        modules.append(DeclaredModule(name=basename(folder), path=folder, kind=ModuleKind.PACKAGE))
    return modules


def _main_modules(unit: str, files: Sequence[str]) -> list[DeclaredEntryPoint]:
    """``pkg/__main__.py`` makes ``python -m pkg`` an entry point."""
    entries = []
    for path in sorted(f for f in files if basename(f) == "__main__.py"):
        folder = parent(path) or "."
        module = folder[len(unit) + 1 :] if unit != "." and folder.startswith(f"{unit}/") else folder
        module = module.removeprefix("src/").replace("/", ".")
        entries.append(
            DeclaredEntryPoint(path, EntryPointKind.SCRIPT, f"{path} runs the package", f"python -m {module}")
        )
    return entries


def _add_requirement(manifest: Manifest, requirement: str, scope: DependencyScope, path: str) -> None:
    match = _REQUIREMENT.match(requirement)
    if match:
        manifest.add_dependency(match.group(1).lower().replace("_", "-"), match.group(3), scope, path)


def _poetry_constraint(spec: Any) -> str | None:
    if isinstance(spec, str):
        return None if spec == "*" else spec
    if isinstance(spec, dict) and isinstance(spec.get("version"), str):
        return str(spec["version"])
    return None


def _is_dev(group: str) -> bool:
    return any(hint in group.lower() for hint in _DEV_HINTS)


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[str]:
    return [str(v) for v in value] if isinstance(value, list) else []


def _str(value: Any) -> str | None:
    return value if isinstance(value, str) and value.strip() else None
