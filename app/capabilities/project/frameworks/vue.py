"""Vue.js (JavaScript/TypeScript)."""

from app.capabilities.project.frameworks.base import ConventionalEntry, FrameworkDetector
from app.capabilities.project.schemas import ArchitectureStyle, EntryPointKind, FrameworkCategory


class VueDetector(FrameworkDetector):
    name = "Vue"
    category = FrameworkCategory.FRONTEND
    language = "JavaScript"
    dependencies = ("vue",)
    markers = ("src/App.vue", "vue.config.*")
    entry_points = (
        ConventionalEntry("src/main.js", EntryPointKind.FRONTEND),
        ConventionalEntry("src/main.ts", EntryPointKind.FRONTEND),
        ConventionalEntry("resources/js/app.js", EntryPointKind.FRONTEND),
        ConventionalEntry("resources/js/app.ts", EntryPointKind.FRONTEND),
    )
    config_files = ("vue.config.*",)
    architecture = ArchitectureStyle.COMPONENT_BASED
