"""Laravel (PHP)."""

from app.capabilities.project.frameworks.base import ConventionalEntry, FrameworkDetector
from app.capabilities.project.schemas import (
    ArchitectureStyle,
    CommandPurpose,
    EntryPointKind,
    FrameworkCategory,
)


class LaravelDetector(FrameworkDetector):
    name = "Laravel"
    category = FrameworkCategory.BACKEND
    language = "PHP"
    dependencies = ("laravel/framework",)
    markers = ("artisan", "bootstrap/app.php", "routes/web.php")
    entry_points = (
        ConventionalEntry("artisan", EntryPointKind.CLI, "php artisan"),
        ConventionalEntry("public/index.php", EntryPointKind.WEB, "php artisan serve"),
        ConventionalEntry("routes/web.php", EntryPointKind.WEB),
        ConventionalEntry("routes/api.php", EntryPointKind.WEB),
    )
    config_files = ("config/app.php", "config/database.php")
    architecture = ArchitectureStyle.MVC
    commands = (
        (CommandPurpose.RUN, "php artisan serve"),
        (CommandPurpose.TEST, "php artisan test"),
    )
