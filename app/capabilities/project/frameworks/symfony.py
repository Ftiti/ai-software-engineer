"""Symfony (PHP). Laravel uses Symfony *components*; only ``symfony/framework-bundle`` means Symfony."""

from app.capabilities.project.frameworks.base import ConventionalEntry, FrameworkDetector
from app.capabilities.project.schemas import (
    ArchitectureStyle,
    CommandPurpose,
    EntryPointKind,
    FrameworkCategory,
)


class SymfonyDetector(FrameworkDetector):
    name = "Symfony"
    category = FrameworkCategory.BACKEND
    language = "PHP"
    dependencies = ("symfony/framework-bundle",)
    markers = ("bin/console", "config/bundles.php", "symfony.lock")
    entry_points = (
        ConventionalEntry("bin/console", EntryPointKind.CLI, "php bin/console"),
        ConventionalEntry("public/index.php", EntryPointKind.WEB, "symfony server:start"),
    )
    config_files = (
        "config/bundles.php",
        "config/services.yaml",
        "config/packages/*.yaml",
        "config/routes.yaml",
    )
    architecture = ArchitectureStyle.MVC
    commands = ((CommandPurpose.RUN, "symfony server:start"),)
