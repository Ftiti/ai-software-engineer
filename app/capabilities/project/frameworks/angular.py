"""Angular (TypeScript)."""

from app.capabilities.project.frameworks.base import ConventionalEntry, FrameworkDetector
from app.capabilities.project.schemas import (
    ArchitectureStyle,
    CommandPurpose,
    EntryPointKind,
    FrameworkCategory,
)


class AngularDetector(FrameworkDetector):
    name = "Angular"
    category = FrameworkCategory.FRONTEND
    language = "TypeScript"
    dependencies = ("@angular/core",)
    markers = ("angular.json", "src/app/app.module.ts", "src/app/app.component.ts", "src/app/app.config.ts")
    entry_points = (ConventionalEntry("src/main.ts", EntryPointKind.FRONTEND, "ng serve"),)
    config_files = ("angular.json",)
    architecture = ArchitectureStyle.COMPONENT_BASED
    commands = ((CommandPurpose.DEV, "ng serve"),)
