"""Complete Project Models on sample projects: User Stories 1, 3 and 4, invalid projects (ERR-001-003)."""

import json
from pathlib import Path

import pytest

from app.capabilities.filesystem import build_filesystem_service
from app.capabilities.project import ProjectService, build_project_service
from app.capabilities.project.exceptions import InvalidProject
from app.capabilities.project.schemas import (
    SCHEMA_VERSION,
    ArchitectureStyle,
    CommandPurpose,
    ConfigCategory,
    EntryPointKind,
    ModuleKind,
    ProjectModel,
    ProjectType,
)
from tests.conftest import make_settings
from tests.unit.project.conftest import Analyze, MakeService, write
from tests.unit.project.samples import (
    FASTAPI,
    LARAVEL,
    MICROSERVICES,
    MIXED,
    MONOREPO,
    REACT,
    SYMFONY,
)


def tool_names(detections: list) -> set[str]:  # type: ignore[type-arg]
    return {d.name for d in detections}


def commands(model: ProjectModel, purpose: CommandPurpose, unit: str = ".") -> list[str]:
    return [c.command for c in model.build.commands if c.purpose is purpose and c.unit == unit]


def entry(model: ProjectModel, path: str):  # type: ignore[no-untyped-def]
    return next(e for e in model.entry_points if e.path == path)


# -- US1: one call explains a project ----------------------------------------------------------------


async def test_laravel_project_model(analyze: Analyze) -> None:
    model = await analyze(LARAVEL)
    assert model.schema_version == SCHEMA_VERSION
    assert model.project.name == "acme/shop"
    assert model.project.primary_language == "PHP"
    assert model.project.type is ProjectType.BACKEND
    assert [(f.name, f.version) for f in model.frameworks] == [("Laravel", "^11.0")]
    assert tool_names(model.build.package_managers) == {"composer", "npm"}
    assert {"Vite"} <= tool_names(model.build.build_tools)
    assert tool_names(model.tests.frameworks) == {"PHPUnit"}
    assert entry(model, "artisan").kind is EntryPointKind.CLI
    assert entry(model, "public/index.php").kind is EntryPointKind.WEB
    assert model.architecture.styles[0].style is ArchitectureStyle.MVC
    assert model.architecture.styles[0].confidence == 1.0  # controllers + models + views folders
    assert ("App", "app", ModuleKind.NAMESPACE) in {(m.name, m.path, m.kind) for m in model.modules}
    assert commands(model, CommandPurpose.TEST) == ["php artisan test"]
    assert commands(model, CommandPurpose.INSTALL) == ["composer install", "npm install"]
    assert "Laravel Pint" in model.conventions.formatters
    assert model.project.description == "A backend PHP project using Laravel, managed with composer and npm."


async def test_platform_requirements_are_not_dependencies(analyze: Analyze) -> None:
    model = await analyze(LARAVEL)
    names = {d.name for d in model.dependencies.external}
    assert {"laravel/framework", "phpunit/phpunit", "vite"} <= names
    assert not {"php", "ext-json"} & names


async def test_vendored_and_generated_folders_are_not_scanned(analyze: Analyze) -> None:
    model = await analyze(LARAVEL)
    assert {"vendor", "storage"} <= set(model.scan.skipped_directories)
    assert len(model.units) == 1  # vendor/laravel/framework/composer.json is not a unit


async def test_secrets_never_appear_and_templates_expose_names_only(analyze: Analyze) -> None:
    model = await analyze(LARAVEL)
    dumped = model.model_dump_json()
    assert "TOP-SECRET-VALUE" not in dumped and "example-password" not in dumped
    assert [e.path for e in model.configuration.environment] == [".env.example"]  # .env is invisible
    template = model.configuration.environment[0]
    assert template.template and template.variables == ["APP_KEY", "APP_NAME", "DB_PASSWORD"]


async def test_symfony_project_model(analyze: Analyze) -> None:
    model = await analyze(SYMFONY)
    assert [f.name for f in model.frameworks] == ["Symfony"]
    assert entry(model, "bin/console").command == "php bin/console"
    assert commands(model, CommandPurpose.TEST) == ["composer test"]  # declared script wins over defaults
    assert "PHPStan" in model.conventions.linters
    framework_config = {c.path for c in model.configuration.files if c.category is ConfigCategory.FRAMEWORK}
    assert {
        "config/bundles.php",
        "config/services.yaml",
        "config/packages/framework.yaml",
    } <= framework_config
    assert "var" in model.scan.skipped_directories


async def test_fastapi_project_model(analyze: Analyze) -> None:
    model = await analyze(FASTAPI)
    assert model.project.type is ProjectType.BACKEND
    assert tool_names(model.build.package_managers) == {"uv"}
    assert tool_names(model.tests.frameworks) == {"pytest"}
    application = entry(model, "app/main.py")
    assert application.kind is EntryPointKind.WEB and application.command == "uv run uvicorn app.main:app"
    assert entry(model, "Dockerfile").command == "uvicorn app.main:app --host 0.0.0.0"
    assert "app/api/routes.py" not in {e.path for e in model.entry_points}  # router, not the application
    assert commands(model, CommandPurpose.TEST) == ["uv run pytest"]
    assert commands(model, CommandPurpose.INSTALL) == ["uv sync"]
    assert [(p.system, p.name) for p in model.configuration.ci] == [("GitHub Actions", "CI")]
    assert model.configuration.docker.dockerfiles == ["Dockerfile"]
    assert ArchitectureStyle.LAYERED in {s.style for s in model.architecture.styles}
    assert {"app/api", "app/services", "app/repositories", "app/models"} <= set(model.architecture.layers)
    dev = {d.name for d in model.dependencies.external if d.scope == "development"}
    assert {"pytest", "ruff", "mypy"} <= dev
    assert {d.name for d in model.dependencies.external if d.scope == "runtime"} == {
        "fastapi",
        "uvicorn",
        "sqlalchemy",
    }


async def test_react_project_model(analyze: Analyze) -> None:
    model = await analyze(REACT)
    assert model.project.type is ProjectType.FRONTEND
    assert model.project.primary_language == "TypeScript"
    assert tool_names(model.build.build_tools) >= {"Vite", "TypeScript compiler"}
    assert tool_names(model.tests.frameworks) == {"Vitest"}
    assert "ESLint" in model.conventions.linters
    assert entry(model, "src/main.tsx").kind is EntryPointKind.FRONTEND
    assert commands(model, CommandPurpose.BUILD) == ["npm run build"]
    assert commands(model, CommandPurpose.TEST) == ["npm test"]
    assert ArchitectureStyle.COMPONENT_BASED in {s.style for s in model.architecture.styles}
    assert "node_modules" in model.scan.skipped_directories and "dist" in model.scan.skipped_directories
    assert "*.test.tsx" in model.tests.file_patterns and model.tests.files == 1


async def test_every_detection_has_confidence_and_evidence(analyze: Analyze) -> None:
    model = await analyze(FASTAPI)
    detections = [
        *model.frameworks,
        *model.architecture.styles,
        *model.build.build_tools,
        *model.tests.frameworks,
    ]
    assert detections and all(0 < d.confidence <= 1 and d.evidence for d in detections)


async def test_the_model_is_deterministic(analyze: Analyze, make_service: MakeService) -> None:
    first = await analyze(MIXED)
    second = await make_service().model(".")
    assert first.model_dump() == second.model_dump()


# -- US3: multi-project repositories ---------------------------------------------------------------


async def test_mixed_repository_has_one_unit_per_project(analyze: Analyze) -> None:
    model = await analyze(MIXED)
    assert model.project.type is ProjectType.FULLSTACK
    units = {u.path: u for u in model.units}
    assert set(units) == {".", "backend", "frontend"}
    assert units["backend"].frameworks == ["Symfony"] and units["backend"].primary_language == "PHP"
    assert units["frontend"].frameworks == ["Vue"] and units["frontend"].package_managers == ["pnpm"]
    assert {(f.name, f.unit) for f in model.frameworks} == {("Symfony", "backend"), ("Vue", "frontend")}
    assert entry(model, "backend/bin/console").unit == "backend"
    assert entry(model, "frontend/src/main.ts").unit == "frontend"
    services = {s.name: s.path for s in model.configuration.docker.services}
    assert services == {"backend": "backend", "frontend": "frontend", "db": None}
    assert model.architecture.services == []  # backend + frontend is not microservices
    assert [p.system for p in model.configuration.ci] == ["GitLab CI"]
    assert commands(model, CommandPurpose.INSTALL, "frontend") == ["pnpm install"]


async def test_npm_workspace_monorepo(analyze: Analyze) -> None:
    model = await analyze(MONOREPO)
    assert model.project.type is ProjectType.MONOREPO
    monorepo = model.architecture.monorepo
    assert monorepo is not None
    assert monorepo.tools == ["Turborepo", "npm workspaces"]
    assert monorepo.packages == ["apps/web", "packages/ui", "packages/utils"]
    assert {(i.source, i.target) for i in model.dependencies.internal} == {
        ("apps/web", "packages/ui"),
        ("apps/web", "packages/utils"),
    }
    assert "@acme/ui" not in {d.name for d in model.dependencies.external}  # internal, not external
    workspace_packages = {m.name for m in model.modules if m.kind is ModuleKind.WORKSPACE_PACKAGE}
    assert workspace_packages == {"web", "@acme/ui", "@acme/utils"}
    assert {(f.name, f.unit) for f in model.frameworks} >= {("Next.js", "apps/web"), ("React", "packages/ui")}


async def test_microservices(analyze: Analyze) -> None:
    model = await analyze(MICROSERVICES)
    assert model.project.type is ProjectType.MICROSERVICES
    assert [s.name for s in model.architecture.services] == ["gateway", "orders", "users"]
    assert model.architecture.styles[0].style is ArchitectureStyle.MICROSERVICES
    assert {(f.name, f.unit) for f in model.frameworks} == {
        ("FastAPI", "services/users"),
        ("Express", "services/orders"),
        ("Express", "services/gateway"),
    }
    assert entry(model, "services/users/main.py").command == "uvicorn main:app"


async def test_a_path_inside_the_project_climbs_to_its_root(analyze: Analyze) -> None:
    model = await analyze(FASTAPI, "app/api")
    assert model.project.root == "."
    assert model.project.name == "inventory-api"


async def test_a_unit_folder_is_its_own_project_root(analyze: Analyze) -> None:
    model = await analyze(MIXED, "frontend/src")
    assert model.project.root == "frontend"
    assert [f.name for f in model.frameworks] == ["Vue"]


# -- US4: conventions ------------------------------------------------------------------------------


async def test_conventions_from_configuration_and_code(analyze: Analyze) -> None:
    model = await analyze(
        {**FASTAPI, ".editorconfig": "root = true\n[*]\nindent_style = space\n[*.py]\nindent_size = 4\n"}
    )
    conventions = model.conventions
    assert (conventions.indent_style, conventions.indent_size, conventions.line_length) == ("space", 4, 100)
    assert conventions.naming == {"class": "PascalCase", "function": "snake_case"}
    assert conventions.linters == ["Ruff"] and conventions.type_checkers == ["mypy"]
    assert any("tool.ruff.line-length = 100" in e for e in conventions.evidence)
    assert model.tests.directories == ["tests"] and model.tests.file_patterns == ["test_*.py"]


async def test_editorconfig_without_code(analyze: Analyze) -> None:
    model = await analyze(LARAVEL)
    assert (model.conventions.indent_style, model.conventions.indent_size) == ("space", 4)
    assert model.conventions.naming == {}  # PHP is not parsed by code intelligence yet


# -- Invalid projects (ERR-001-003) ----------------------------------------------------------------


@pytest.mark.parametrize("path", ["missing", "../", "/etc"])
async def test_invalid_paths_are_refused(service: ProjectService, path: str) -> None:
    with pytest.raises(InvalidProject, match="is not a project folder"):
        await service.model(path)


async def test_a_file_is_not_a_project(service: ProjectService, workspace: Path) -> None:
    write(workspace, {"README.md": "# hi\n"})
    with pytest.raises(InvalidProject, match="not a project folder"):
        await service.model("README.md")


async def test_an_empty_folder_is_an_unknown_project(service: ProjectService) -> None:
    model = await service.model()
    assert model.project.type is ProjectType.UNKNOWN
    assert model.frameworks == [] and model.languages == []
    assert any("No recognizable project" in w for w in model.warnings)


async def test_a_malformed_manifest_is_a_warning(analyze: Analyze) -> None:
    files = {**REACT, "package.json": "{ not json"}
    model = await analyze(files)
    assert any("'package.json' is malformed" in w for w in model.warnings)
    assert model.project.primary_language == "TypeScript"  # the rest of the analysis still ran
    assert {"Vite", "TypeScript compiler"} <= tool_names(model.build.build_tools)  # from config files


async def test_scan_budget_makes_a_partial_model(workspace: Path) -> None:
    write(workspace, {f"src/m{i}.py": "x = 1\n" for i in range(30)})
    settings = make_settings(fs_workspace_root=workspace, project_max_files=10)
    model = await build_project_service(settings, build_filesystem_service(settings)).model()
    assert model.scan.truncated and model.scan.files == 10
    assert any("PROJECT_MAX_FILES=10" in w for w in model.warnings)


async def test_model_is_json_serialisable(analyze: Analyze) -> None:
    model = await analyze(MIXED)
    assert json.loads(model.model_dump_json())["project"]["type"] == "fullstack"
