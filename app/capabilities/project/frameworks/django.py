"""Django (Python). Django apps (folders with ``apps.py``) are reported as modules."""

from app.capabilities.project.frameworks.base import ConventionalEntry, FrameworkDetector
from app.capabilities.project.indexer import UnitContext
from app.capabilities.project.paths import basename, parent
from app.capabilities.project.schemas import (
    ArchitectureStyle,
    CommandPurpose,
    EntryPoint,
    EntryPointKind,
    FrameworkCategory,
    Module,
    ModuleKind,
)


class DjangoDetector(FrameworkDetector):
    name = "Django"
    category = FrameworkCategory.BACKEND
    language = "Python"
    dependencies = ("django",)
    markers = ("manage.py", "*/settings.py", "*/settings/__init__.py")
    entry_points = (
        ConventionalEntry("manage.py", EntryPointKind.CLI, "{prefix}python manage.py"),
        ConventionalEntry("*/wsgi.py", EntryPointKind.WEB),
        ConventionalEntry("*/asgi.py", EntryPointKind.WEB),
        ConventionalEntry("*/urls.py", EntryPointKind.WEB),
    )
    config_files = ("*/settings.py", "*/settings/*.py")
    architecture = ArchitectureStyle.MVC  # model-template-view
    commands = (
        (CommandPurpose.RUN, "{prefix}python manage.py runserver"),
        (CommandPurpose.TEST, "{prefix}python manage.py test"),
    )

    def find_entry_points(self, unit: UnitContext) -> list[EntryPoint]:
        # Only the project's root urls.py (next to settings) is an entry point, not every app's.
        settings_dirs = {parent(p) for p in unit.find("settings.py")} | {
            parent(parent(p) or "") for p in unit.find("settings/__init__.py")
        }
        return [
            e
            for e in super().find_entry_points(unit)
            if basename(e.path) != "urls.py" or parent(e.path) in settings_dirs
        ]

    def find_modules(self, unit: UnitContext) -> list[Module]:
        return [
            Module(name=basename(folder), path=folder, kind=ModuleKind.APP, unit=unit.path)
            for path in unit.find("apps.py")
            if (folder := parent(path)) is not None
        ]
