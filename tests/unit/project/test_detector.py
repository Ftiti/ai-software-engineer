"""Detector rules: languages, tools, CI, containers, architecture styles, project types (FR-004-015)."""

import pytest

from app.capabilities.project.detector import language_of, project_type
from app.capabilities.project.paths import normalize
from app.capabilities.project.schemas import (
    ArchitectureStyle,
    LanguageKind,
    ProjectType,
    ToolCategory,
)
from tests.unit.project.conftest import Analyze
from tests.unit.project.samples import ANGULAR, EXPRESS, NEST


@pytest.mark.parametrize(
    ("path", "language"),
    [
        ("a/b.py", "Python"),
        ("x.blade.php", "Blade"),
        ("Index.PHP", "PHP"),
        ("App.tsx", "TypeScript"),
        ("App.vue", "Vue"),
        ("Dockerfile", "Dockerfile"),
        ("docs/README.md", "Markdown"),
        (".py", None),
        ("LICENSE", None),
    ],
)
def test_language_of(path: str, language: str | None) -> None:
    rule = language_of(path)
    assert (rule.name if rule else None) == language


def test_normalize() -> None:
    assert normalize("a/./b/../c") == "a/c" and normalize("./x") == "x" and normalize(".") == "."


async def test_languages_shares_and_kinds(analyze: Analyze) -> None:
    model = await analyze({"a.py": "x" * 300, "b.js": "x" * 100, "c.md": "x" * 1000, "d.json": "{}"})
    usage = {lang.name: lang for lang in model.languages}
    assert [lang.name for lang in model.languages][:2] == ["Python", "JavaScript"]  # programming first
    assert (usage["Python"].share, usage["JavaScript"].share) == (0.75, 0.25)
    assert usage["Markdown"].kind is LanguageKind.DOCUMENTATION and usage["Markdown"].share == 0
    assert model.project.primary_language == "Python"


async def test_angular_tools(analyze: Analyze) -> None:
    model = await analyze(ANGULAR)
    assert {d.name for d in model.tests.frameworks} == {"Jasmine", "Karma"}
    assert "Angular CLI" in {d.name for d in model.build.build_tools}
    assert any(e.path == "src/main.ts" and e.command == "ng serve" for e in model.entry_points)
    assert "*.spec.ts" in model.tests.file_patterns


async def test_tool_confidence_grows_with_evidence(analyze: Analyze) -> None:
    model = await analyze({**EXPRESS, "jest.config.js": ""})
    jest = next(d for d in model.tests.frameworks if d.name == "Jest")
    assert jest.confidence == 1.0 and len(jest.evidence) == 2
    assert jest.category is ToolCategory.TEST_FRAMEWORK and jest.units == ["."]


async def test_docker_ci_and_kubernetes(analyze: Analyze) -> None:
    deployment = "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: {name}\n---\nkind: Service\n"
    model = await analyze(
        {
            "Dockerfile": "FROM node:20\nENTRYPOINT node\nCMD server.js\n",
            ".dockerignore": "node_modules\n",
            "compose.yaml": "services:\n  web:\n    build: .\n",
            "deploy/k8s/api.yaml": deployment.format(name="api"),
            "deploy/k8s/worker.yaml": deployment.format(name="worker"),
            "Jenkinsfile": "pipeline {}\n",
            ".circleci/config.yml": "version: 2.1\n",
        }
    )
    docker = model.configuration.docker
    assert docker.dockerfiles == ["Dockerfile"] and docker.compose_files == ["compose.yaml"]
    assert [(s.name, s.path) for s in docker.services] == [("web", ".")]
    assert {p.system for p in model.configuration.ci} == {"Jenkins", "CircleCI"}
    assert next(e for e in model.entry_points if e.path == "Dockerfile").command == "node server.js"
    assert [s.name for s in model.architecture.services] == ["api", "worker"]  # Kubernetes deployments
    assert model.project.type is ProjectType.MICROSERVICES


async def test_clean_and_hexagonal_architectures(analyze: Analyze) -> None:
    clean = await analyze(
        {f"src/{layer}/x.py": "" for layer in ("Domain", "Application", "Infrastructure", "Presentation")}
    )
    styles = {s.style: s for s in clean.architecture.styles}
    assert styles[ArchitectureStyle.CLEAN].confidence == 1.0
    assert {"src/Domain", "src/Application", "src/Infrastructure"} <= set(clean.architecture.layers)


async def test_hexagonal_and_modular(analyze: Analyze) -> None:
    model = await analyze(
        {
            "core/domain/order.py": "",
            "core/ports/repository.py": "",
            "adapters/postgres.py": "",
            "modules/billing/a.py": "",
            "modules/shipping/a.py": "",
            "tests/domain/test_x.py": "",
        }
    )
    styles = {s.style for s in model.architecture.styles}
    assert {ArchitectureStyle.HEXAGONAL, ArchitectureStyle.MODULAR} <= styles


async def test_test_folders_do_not_count_as_architecture(analyze: Analyze) -> None:
    model = await analyze({f"tests/{d}/x.py": "" for d in ("controllers", "models", "views")})
    assert ArchitectureStyle.MVC not in {s.style for s in model.architecture.styles}


async def test_nest_is_modular_with_its_modules(analyze: Analyze) -> None:
    model = await analyze(NEST)
    assert ArchitectureStyle.MODULAR in {s.style for s in model.architecture.styles}
    assert {m.name for m in model.modules} == {"app", "users"}


async def test_cli_and_library_types(analyze: Analyze, workspace) -> None:  # type: ignore[no-untyped-def]
    cli = await analyze(
        {
            "pyproject.toml": '[project]\nname = "tool"\n[project.scripts]\ntool = "tool:main"\n',
            "tool/__init__.py": "",
        }
    )
    assert cli.project.type is ProjectType.CLI and cli.project.description.startswith(
        "A Python command-line tool"
    )


async def test_library_type(analyze: Analyze) -> None:
    model = await analyze({"package.json": '{"name": "left-pad", "main": "index.js"}', "index.js": "x"})
    assert model.project.type is ProjectType.LIBRARY
    assert model.project.description == "A JavaScript library, managed with npm."


def test_project_type_precedence() -> None:
    assert project_type([], {ArchitectureStyle.CLI, ArchitectureStyle.LIBRARY}, None, []) is ProjectType.CLI
    assert project_type([], set(), None, []) is ProjectType.UNKNOWN
