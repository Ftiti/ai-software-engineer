"""Ecosystem plug-ins: manifests -> dependencies, package managers, scripts, workspaces (FR-006, 016)."""

import json
from pathlib import Path

import pytest

from app.capabilities.filesystem import FilesystemService
from app.capabilities.project.ecosystems import Manifest, default_ecosystems
from app.capabilities.project.scanner import ProjectScanner, ScanPolicy
from app.capabilities.project.schemas import CommandPurpose, DependencyScope, EntryPointKind
from tests.unit.project.conftest import write


@pytest.fixture
def parse(files: FilesystemService, workspace: Path):  # type: ignore[no-untyped-def]
    def run(tree: dict[str, str], unit: str = ".") -> dict[str, Manifest]:
        write(workspace, tree)
        scanner = ProjectScanner(files, ScanPolicy())
        scan = scanner.scan(".")
        reader = scanner.reader(scan)
        paths = [f.path for f in scan.files]
        found = {}
        for ecosystem in default_ecosystems().ecosystems:
            manifest = ecosystem.parse(unit, paths, reader)
            if manifest is not None:
                found[ecosystem.name] = manifest
        return found

    return run


def deps(manifest: Manifest) -> dict[str, tuple[str | None, DependencyScope]]:
    return {d.name: (d.constraint, d.scope) for d in manifest.dependencies}


@pytest.mark.parametrize(
    ("lock", "manager", "install", "test"),
    [
        ("package-lock.json", "npm", "npm install", "npm test"),
        ("yarn.lock", "yarn", "yarn install", "yarn test"),
        ("pnpm-lock.yaml", "pnpm", "pnpm install", "pnpm test"),
        ("bun.lockb", "bun", "bun install", "bun run test"),
    ],
)
def test_node_package_manager_from_lock_file(parse, lock: str, manager: str, install: str, test: str) -> None:  # type: ignore[no-untyped-def]
    node = parse({"package.json": json.dumps({"scripts": {"test": "jest"}}), lock: ""})["node"]
    assert node.package_manager == manager
    assert [(c.purpose, c.command) for c in node.commands] == [
        (CommandPurpose.INSTALL, install),
        (CommandPurpose.TEST, test),
    ]


def test_node_manifest(parse) -> None:  # type: ignore[no-untyped-def]
    package = {
        "name": "@acme/cli",
        "packageManager": "pnpm@9.1.0",
        "main": "./lib/index.js",
        "bin": {"acme": "./bin/acme.js"},
        "dependencies": {"commander": "^12"},
        "devDependencies": {"jest": "^29"},
        "peerDependencies": {"react": ">=18"},
        "workspaces": {"packages": ["packages/*"]},
    }
    node = parse({"package.json": json.dumps(package)})["node"]
    assert node.name == "@acme/cli" and node.package_manager == "pnpm" and node.library
    assert deps(node) == {
        "commander": ("^12", DependencyScope.RUNTIME),
        "jest": ("^29", DependencyScope.DEVELOPMENT),
        "react": (">=18", DependencyScope.PEER),
    }
    assert node.workspaces == ["packages/*"] and node.workspace_tool == "pnpm workspaces"
    assert [(e.path, e.kind, e.command) for e in node.entry_points] == [
        ("lib/index.js", EntryPointKind.SCRIPT, None),
        ("bin/acme.js", EntryPointKind.CLI, "acme"),
    ]


def test_pnpm_workspace_file(parse) -> None:  # type: ignore[no-untyped-def]
    node = parse({"package.json": "{}", "pnpm-workspace.yaml": "packages:\n  - 'apps/*'\n  - '!apps/old'\n"})[
        "node"
    ]
    assert node.workspaces == ["apps/*"]


def test_composer_manifest(parse) -> None:  # type: ignore[no-untyped-def]
    composer = {
        "name": "acme/lib",
        "type": "library",
        "require": {"php": "^8.2", "ext-mbstring": "*", "guzzlehttp/guzzle": "^7.8"},
        "require-dev": {"pestphp/pest": "^2"},
        "autoload": {"psr-4": {"Acme\\Lib\\": ["src/", "lib/"]}},
        "bin": ["bin/acme"],
        "scripts": {"test": ["@php vendor/bin/pest"], "post-install-cmd": "echo"},
    }
    php = parse({"composer.json": json.dumps(composer)})["php"]
    assert php.package_manager == "composer" and php.library
    assert deps(php) == {
        "guzzlehttp/guzzle": ("^7.8", DependencyScope.RUNTIME),
        "pestphp/pest": ("^2", DependencyScope.DEVELOPMENT),
    }
    assert [(m.name, m.path) for m in php.modules] == [("Acme\\Lib", "src"), ("Acme\\Lib", "lib")]
    assert [e.path for e in php.entry_points] == ["bin/acme"]
    assert [c.command for c in php.commands] == ["composer install", "composer test"]


PYPROJECT_POETRY = """\
[tool.poetry]
name = "shop"
[tool.poetry.dependencies]
python = "^3.12"
django = "^5.0"
celery = {version = "^5.3", extras = ["redis"]}
[tool.poetry.group.dev.dependencies]
pytest = "*"
[tool.poetry.scripts]
shop = "shop.cli:main"
[build-system]
build-backend = "poetry.core.masonry.api"
"""


def test_poetry_project(parse) -> None:  # type: ignore[no-untyped-def]
    python = parse(
        {"pyproject.toml": PYPROJECT_POETRY, "poetry.lock": "", "shop/__init__.py": "", "shop/cli.py": ""}
    )["python"]
    assert python.package_manager == "poetry" and python.run_prefix == "poetry run "
    assert deps(python) == {
        "django": ("^5.0", DependencyScope.RUNTIME),
        "celery": ("^5.3", DependencyScope.RUNTIME),
        "pytest": (None, DependencyScope.DEVELOPMENT),
    }
    assert [(e.kind, e.command) for e in python.entry_points] == [(EntryPointKind.CLI, "shop")]
    assert [m.name for m in python.modules] == ["shop"]
    assert python.library


def test_requirements_and_main_module(parse) -> None:  # type: ignore[no-untyped-def]
    tree = {
        "requirements.txt": (
            "# comment\nrequests==2.32.0\n-e .\nhttps://x/y.whl\nNumpy_Utils[fast]>=1 ; python_version>'3'\n"
        ),
        "requirements/dev.txt": "black\n",
        "src/tool/__init__.py": "",
        "src/tool/__main__.py": "",
        "tests/__init__.py": "",
    }
    python = parse(tree)["python"]
    assert python.package_manager == "pip" and not python.library
    assert deps(python) == {
        "requests": ("==2.32.0", DependencyScope.RUNTIME),
        "numpy-utils": (">=1", DependencyScope.RUNTIME),
        "black": (None, DependencyScope.DEVELOPMENT),
    }
    assert [c.command for c in python.commands] == ["pip install -r requirements.txt"]
    assert [m.name for m in python.modules] == ["tool"]  # tests is not a package of the project
    assert [(e.path, e.command) for e in python.entry_points] == [("src/tool/__main__.py", "python -m tool")]


def test_uv_and_pipenv_detection(parse, workspace: Path) -> None:  # type: ignore[no-untyped-def]
    uv = parse({"pyproject.toml": '[project]\nname = "x"\n[tool.uv.workspace]\nmembers = ["libs/*"]\n'})[
        "python"
    ]
    assert uv.package_manager == "uv" and uv.workspace_tool == "uv workspaces" and uv.workspaces == ["libs/*"]
    (workspace / "pyproject.toml").unlink()
    pipenv = parse({"Pipfile": '[packages]\nflask = "*"\n[dev-packages]\npytest = ">=8"\n'})["python"]
    assert pipenv.package_manager == "pipenv"
    assert deps(pipenv) == {
        "flask": (None, DependencyScope.RUNTIME),
        "pytest": (">=8", DependencyScope.DEVELOPMENT),
    }


def test_go_cargo_bundler_maven_gradle(parse) -> None:  # type: ignore[no-untyped-def]
    found = parse(
        {
            "go.mod": (
                "module example.com/api\n\ngo 1.22\n\nrequire (\n\tgithub.com/gin-gonic/gin v1.10.0\n)\n"
            ),
            "Cargo.toml": (
                '[package]\nname = "engine"\n[dependencies]\nserde = { version = "1" }\ntokio = "1.38"\n'
            ),
            "src/main.rs": "",
            "Gemfile": "source 'x'\ngem 'rails', '~> 7.1'\ngroup :test do\n  gem 'rspec'\nend\n",
            "pom.xml": "<project/>",
            "build.gradle.kts": "",
            "gradlew": "",
        }
    )
    assert found["go"].name == "example.com/api" and deps(found["go"]) == {
        "github.com/gin-gonic/gin": ("v1.10.0", DependencyScope.RUNTIME)
    }
    assert set(deps(found["rust"])) == {"serde", "tokio"} and "cargo run" in [
        c.command for c in found["rust"].commands
    ]
    assert deps(found["ruby"]) == {
        "rails": ("~> 7.1", DependencyScope.RUNTIME),
        "rspec": (None, DependencyScope.DEVELOPMENT),
    }
    assert found["maven"].package_manager == "maven"
    assert [c.command for c in found["gradle"].commands] == ["./gradlew build", "./gradlew test"]


def test_manifests_of_nested_folders_belong_to_their_own_unit(parse) -> None:  # type: ignore[no-untyped-def]
    assert parse({"web/package.json": "{}"}) == {}
    assert set(parse({"web/package.json": "{}"}, unit="web")) == {"node"}
