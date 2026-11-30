"""PHP: ``composer.json`` with Composer."""

from collections.abc import Sequence
from typing import Any

from app.capabilities.project.ecosystems.base import DeclaredEntryPoint, DeclaredModule, Ecosystem, Manifest
from app.capabilities.project.paths import join
from app.capabilities.project.scanner import FileReader
from app.capabilities.project.schemas import CommandPurpose, DependencyScope, EntryPointKind, ModuleKind

SCRIPT_PURPOSES = {
    "test": CommandPurpose.TEST,
    "tests": CommandPurpose.TEST,
    "lint": CommandPurpose.LINT,
    "cs": CommandPurpose.LINT,
    "phpstan": CommandPurpose.TYPECHECK,
    "analyse": CommandPurpose.TYPECHECK,
    "format": CommandPurpose.FORMAT,
    "dev": CommandPurpose.DEV,
    "build": CommandPurpose.BUILD,
}


class PhpEcosystem(Ecosystem):
    name = "php"
    manifest_files = ("composer.json",)

    def parse(self, unit: str, files: Sequence[str], reader: FileReader) -> Manifest | None:
        found = self.in_unit(unit, files, "composer.json")
        if not found:
            return None
        path = found[0]
        data = reader.data(path)
        package: dict[str, Any] = data if isinstance(data, dict) else {}
        manifest = Manifest(ecosystem=self.name, unit=unit, files=[path], name=_str(package.get("name")))
        manifest.package_manager = "composer"

        for key, scope in (
            ("require", DependencyScope.RUNTIME),
            ("require-dev", DependencyScope.DEVELOPMENT),
        ):
            for name, constraint in _dict(package.get(key)).items():
                if _is_package(str(name)):
                    manifest.add_dependency(str(name), _str(constraint), scope, path)

        for kind in ("psr-4", "psr-0"):
            for namespace, folders in _dict(_dict(package.get("autoload")).get(kind)).items():
                for folder in folders if isinstance(folders, list) else [folders]:
                    manifest.modules.append(
                        DeclaredModule(
                            name=str(namespace).rstrip("\\") or "(global)",
                            path=join(unit, str(folder).rstrip("/")),
                            kind=ModuleKind.NAMESPACE,
                        )
                    )
        bins = package.get("bin")
        for target in bins if isinstance(bins, list) else [bins] if isinstance(bins, str) else []:
            manifest.entry_points.append(
                DeclaredEntryPoint(join(unit, str(target)), EntryPointKind.CLI, f"'bin' in {path}")
            )
        manifest.library = package.get("type") == "library"  # applications declare "project"

        manifest.scripts = {str(k): _script(v) for k, v in _dict(package.get("scripts")).items()}
        manifest.add_command(CommandPurpose.INSTALL, "composer install", path)
        for script in manifest.scripts:
            purpose = SCRIPT_PURPOSES.get(script)
            if purpose is not None:
                manifest.add_command(purpose, f"composer {script}", f"{path} scripts")
        return manifest


def _is_package(name: str) -> bool:
    """Platform requirements (``php``, ``ext-json``...) are not packages."""
    return "/" in name


def _script(value: Any) -> str:
    return " && ".join(str(v) for v in value) if isinstance(value, list) else str(value)


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _str(value: Any) -> str | None:
    return value if isinstance(value, str) and value.strip() else None
