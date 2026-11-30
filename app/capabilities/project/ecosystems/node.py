"""Node.js: ``package.json`` with npm, Yarn, pnpm or Bun."""

from collections.abc import Sequence
from typing import Any

from app.capabilities.project.ecosystems.base import DeclaredEntryPoint, Ecosystem, Manifest
from app.capabilities.project.paths import join
from app.capabilities.project.scanner import FileReader
from app.capabilities.project.schemas import CommandPurpose, DependencyScope, EntryPointKind

# Lock file -> package manager, by priority.
LOCK_FILES = (
    ("pnpm-lock.yaml", "pnpm"),
    ("yarn.lock", "yarn"),
    ("bun.lock", "bun"),
    ("bun.lockb", "bun"),
    ("package-lock.json", "npm"),
    ("npm-shrinkwrap.json", "npm"),
)
SCOPES = (
    ("dependencies", DependencyScope.RUNTIME),
    ("devDependencies", DependencyScope.DEVELOPMENT),
    ("peerDependencies", DependencyScope.PEER),
    ("optionalDependencies", DependencyScope.OPTIONAL),
)
# Script name -> purpose.
SCRIPT_PURPOSES = {
    "build": CommandPurpose.BUILD,
    "test": CommandPurpose.TEST,
    "start": CommandPurpose.RUN,
    "serve": CommandPurpose.DEV,
    "dev": CommandPurpose.DEV,
    "lint": CommandPurpose.LINT,
    "format": CommandPurpose.FORMAT,
    "typecheck": CommandPurpose.TYPECHECK,
    "type-check": CommandPurpose.TYPECHECK,
}


class NodeEcosystem(Ecosystem):
    name = "node"
    manifest_files = ("package.json",)

    def parse(self, unit: str, files: Sequence[str], reader: FileReader) -> Manifest | None:
        found = self.in_unit(unit, files, "package.json")
        if not found:
            return None
        path = found[0]
        data = reader.data(path)
        package: dict[str, Any] = data if isinstance(data, dict) else {}
        manager = _package_manager(unit, files, package)
        manifest = Manifest(ecosystem=self.name, unit=unit, files=[path], name=_str(package.get("name")))
        manifest.package_manager = manager

        for key, scope in SCOPES:
            for name, constraint in _dict(package.get(key)).items():
                manifest.add_dependency(str(name), _str(constraint), scope, path)

        manifest.scripts = {str(k): str(v) for k, v in _dict(package.get("scripts")).items()}
        manifest.workspaces = _workspaces(package, unit, files, reader)
        if manifest.workspaces:
            manifest.workspace_tool = (
                "pnpm workspaces" if manager == "pnpm" else f"{_label(manager)} workspaces"
            )

        main = _str(package.get("main")) or _str(package.get("module"))
        if main:
            manifest.entry_points.append(
                DeclaredEntryPoint(
                    join(unit, main.removeprefix("./")), EntryPointKind.SCRIPT, f"'main' in {path}"
                )
            )
        for command, target in _bin(package).items():
            manifest.entry_points.append(
                DeclaredEntryPoint(
                    join(unit, target.removeprefix("./")), EntryPointKind.CLI, f"'bin' in {path}", command
                )
            )
        manifest.library = not package.get("private", False) and bool(
            package.get("main") or package.get("exports") or package.get("module")
        )

        manifest.add_command(CommandPurpose.INSTALL, f"{manager} install", path)
        for script in manifest.scripts:
            purpose = SCRIPT_PURPOSES.get(script)
            if purpose is not None:
                manifest.add_command(purpose, _run(manager, script), f"{path} scripts")
        return manifest


def _package_manager(unit: str, files: Sequence[str], package: dict[str, Any]) -> str:
    declared = _str(package.get("packageManager"))
    if declared:
        return declared.split("@", 1)[0]
    present = set(Ecosystem.in_unit(unit, files, *(name for name, _ in LOCK_FILES)))
    for name, manager in LOCK_FILES:
        if join(unit, name) in present:
            return manager
    return "npm"


def _workspaces(package: dict[str, Any], unit: str, files: Sequence[str], reader: FileReader) -> list[str]:
    declared = package.get("workspaces")
    if isinstance(declared, dict):
        declared = declared.get("packages")
    globs = [str(g) for g in declared] if isinstance(declared, list) else []
    if Ecosystem.in_unit(unit, files, "pnpm-workspace.yaml"):
        data = reader.data(join(unit, "pnpm-workspace.yaml"))
        if isinstance(data, dict) and isinstance(data.get("packages"), list):
            globs += [str(g) for g in data["packages"] if not str(g).startswith("!")]
    return sorted(set(globs))


def _bin(package: dict[str, Any]) -> dict[str, str]:
    value = package.get("bin")
    if isinstance(value, str):
        name = str(package.get("name") or "bin").rsplit("/", 1)[-1]
        return {name: value}
    return {str(k): str(v) for k, v in _dict(value).items()}


def _run(manager: str, script: str) -> str:
    if manager == "npm":
        return f"npm {script}" if script in ("test", "start") else f"npm run {script}"
    return f"{manager} run {script}" if manager == "bun" else f"{manager} {script}"


def _label(manager: str) -> str:
    return {"npm": "npm", "yarn": "Yarn", "bun": "Bun"}.get(manager, manager)


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _str(value: Any) -> str | None:
    return value if isinstance(value, str) and value.strip() else None
