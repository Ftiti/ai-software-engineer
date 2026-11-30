"""Node.js server frameworks: Express and NestJS.

NestJS runs on Express through ``@nestjs/platform-express``; Express is reported only when it is a
direct dependency, i.e. when the project uses it itself.
"""

from app.capabilities.project.frameworks.base import ConventionalEntry, FrameworkDetector
from app.capabilities.project.indexer import UnitContext
from app.capabilities.project.paths import basename
from app.capabilities.project.schemas import (
    ArchitectureStyle,
    EntryPointKind,
    FrameworkCategory,
    Module,
    ModuleKind,
)

_WEB = EntryPointKind.WEB


class ExpressDetector(FrameworkDetector):
    name = "Express"
    category = FrameworkCategory.BACKEND
    language = "JavaScript"
    dependencies = ("express",)
    markers = ("routes", "src/routes")
    entry_points = tuple(
        ConventionalEntry(pattern, _WEB)
        for pattern in ("server.js", "app.js", "index.js", "src/server.*", "src/app.*", "src/index.*")
    )


class NestDetector(FrameworkDetector):
    name = "NestJS"
    category = FrameworkCategory.BACKEND
    language = "TypeScript"
    dependencies = ("@nestjs/core",)
    markers = ("nest-cli.json", "src/app.module.ts")
    entry_points = (ConventionalEntry("src/main.ts", _WEB),)
    config_files = ("nest-cli.json",)
    architecture = ArchitectureStyle.MODULAR

    def find_modules(self, unit: UnitContext) -> list[Module]:
        return [
            Module(
                name=basename(path).removesuffix(".module.ts"),
                path=path,
                kind=ModuleKind.PACKAGE,
                unit=unit.path,
            )
            for path in unit.find("*.module.ts")
        ]
