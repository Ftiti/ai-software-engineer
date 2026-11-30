"""React and Next.js (JavaScript/TypeScript). A Next.js project is reported as both: Next.js is
the framework, React the UI library it is built on (both are direct dependencies)."""

from app.capabilities.project.frameworks.base import ConventionalEntry, FrameworkDetector
from app.capabilities.project.schemas import ArchitectureStyle, EntryPointKind, FrameworkCategory

_FRONTEND = EntryPointKind.FRONTEND


class ReactDetector(FrameworkDetector):
    name = "React"
    category = FrameworkCategory.FRONTEND
    language = "JavaScript"
    dependencies = ("react",)
    markers = ("src/App.jsx", "src/App.tsx", "src/App.js")
    entry_points = (
        ConventionalEntry("src/main.jsx", _FRONTEND),
        ConventionalEntry("src/main.tsx", _FRONTEND),
        ConventionalEntry("src/index.jsx", _FRONTEND),
        ConventionalEntry("src/index.tsx", _FRONTEND),
        ConventionalEntry("src/index.js", _FRONTEND),
        ConventionalEntry("resources/js/app.jsx", _FRONTEND),
        ConventionalEntry("resources/js/app.tsx", _FRONTEND),
    )
    architecture = ArchitectureStyle.COMPONENT_BASED


class NextDetector(FrameworkDetector):
    name = "Next.js"
    category = FrameworkCategory.FULLSTACK
    language = "JavaScript"
    dependencies = ("next",)
    markers = ("next.config.*", "pages", "app/layout.*", "src/app/layout.*", "src/pages")
    entry_points = tuple(
        ConventionalEntry(pattern, EntryPointKind.WEB)
        for pattern in (
            "app/layout.*",
            "app/page.*",
            "src/app/layout.*",
            "src/app/page.*",
            "pages/_app.*",
            "pages/index.*",
            "src/pages/_app.*",
            "src/pages/index.*",
        )
    )
    config_files = ("next.config.*",)
    architecture = ArchitectureStyle.COMPONENT_BASED
