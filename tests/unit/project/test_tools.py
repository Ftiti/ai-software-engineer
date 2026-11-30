"""Project tools through the tool system: registration, slices, errors, rename, real Git (US2, AC-1)."""

import subprocess
from pathlib import Path

import pytest

from app.capabilities.git import build_git_service
from app.capabilities.project import ProjectService
from app.capabilities.project.analyzer import MAX_SUMMARY_WORDS
from app.capabilities.project.prompts import PROJECT_PROMPT
from app.capabilities.project.tool import project_tools
from app.container import build_capabilities, build_local_tools
from app.tools import ToolManager, ToolRegistry, ToolRequest
from app.tools.adapters import LocalToolAdapter
from tests.conftest import make_settings
from tests.unit.project.conftest import MakeService, write
from tests.unit.project.samples import FASTAPI, MIXED, MONOREPO

TOOL_NAMES = [
    "analyze_project",
    "detect_architecture",
    "detect_dependencies",
    "detect_entrypoints",
    "detect_framework",
    "detect_language",
    "summarize_project",
]


@pytest.fixture
def manager(service: ProjectService) -> ToolManager:
    return ToolManager(ToolRegistry(LocalToolAdapter(t) for t in project_tools(service)))


def call(name: str, **arguments: object) -> ToolRequest:
    return ToolRequest(tool_name=name, arguments=arguments, call_id=name)


def test_the_capability_is_registered_next_to_every_other(workspace: Path) -> None:
    settings = make_settings(fs_workspace_root=workspace)
    names = [t.name for t in build_local_tools(settings)]
    assert set(TOOL_NAMES) <= set(names) and len(names) == len(set(names))
    assert "analyze_code" in names  # code intelligence's tool, renamed (Q1)
    project = next(c for c in build_capabilities(settings) if c.name == "project")
    assert sorted(t.name for t in project.tools) == TOOL_NAMES and project.prompt == PROJECT_PROMPT


def test_the_engine_works_without_git(workspace: Path) -> None:
    settings = make_settings(fs_workspace_root=workspace, git_enabled=False, terminal_enabled=False)
    assert set(TOOL_NAMES) <= {t.name for t in build_local_tools(settings)}


async def test_each_tool_returns_its_slice_of_the_model(
    manager: ToolManager, service: ProjectService, workspace: Path
) -> None:
    write(workspace, MIXED)
    model = (await manager.execute(call("analyze_project"))).output
    assert model["project"]["type"] == "fullstack"

    languages = (await manager.execute(call("detect_language"))).output
    assert languages["primary_language"] == model["project"]["primary_language"]
    assert {u["path"]: u["primary_language"] for u in languages["units"]}["backend"] == "PHP"

    frameworks = (await manager.execute(call("detect_framework"))).output
    assert frameworks["frameworks"] == model["frameworks"] and set(frameworks) == {
        "root",
        "project_type",
        "frameworks",
    }

    architecture = (await manager.execute(call("detect_architecture"))).output
    assert architecture["architecture"] == model["architecture"]

    entries = (await manager.execute(call("detect_entrypoints"))).output
    assert (
        entries["entry_points"] == model["entry_points"] and entries["commands"] == model["build"]["commands"]
    )

    dependencies = (
        await manager.execute(call("detect_dependencies", unit="backend", include_dev=False))
    ).output
    assert {d["unit"] for d in dependencies["dependencies"]} == {"backend"}
    assert {d["scope"] for d in dependencies["dependencies"]} == {"runtime"}
    assert dependencies["total"] == len(dependencies["dependencies"]) > 0


async def test_dependencies_include_internal_ones(manager: ToolManager, workspace: Path) -> None:
    write(workspace, MONOREPO)
    output = (await manager.execute(call("detect_dependencies"))).output
    assert {(i["source"], i["target"]) for i in output["internal"]} == {
        ("apps/web", "packages/ui"),
        ("apps/web", "packages/utils"),
    }
    assert {p["name"] for p in output["package_managers"]} == {"npm"}


async def test_summary_is_short_and_factual(manager: ToolManager, workspace: Path) -> None:
    write(workspace, FASTAPI)
    output = (await manager.execute(call("summarize_project"))).output
    assert len(output["summary"].split()) <= MAX_SUMMARY_WORDS
    assert output["summary"].startswith("A backend Python project using FastAPI, managed with uv.")
    assert "`uv run pytest`" in output["summary"]
    assert (output["type"], output["frameworks"], output["test_frameworks"]) == (
        "backend",
        ["FastAPI"],
        ["pytest"],
    )


async def test_summary_stays_within_the_word_limit_on_a_big_repository(
    manager: ToolManager, workspace: Path
) -> None:
    services = {
        f"svc{i}/package.json": f'{{"name": "svc{i}", "dependencies": {{"express": "^4"}}}}'
        for i in range(40)
    }
    write(workspace, services | {f"svc{i}/Dockerfile": "FROM node\n" for i in range(40)})
    output = (await manager.execute(call("summarize_project"))).output
    assert output["type"] == "microservices" and len(output["summary"].split()) <= MAX_SUMMARY_WORDS


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        ({"path": "missing"}, "'missing' is not a project folder"),
        ({"path": "../"}, "is not a project folder"),
        ({"path": "README.md"}, "is not a project folder"),
        ({"path": 3}, "Invalid arguments"),
    ],
)
async def test_errors_are_readable_tool_results(
    manager: ToolManager, workspace: Path, arguments: dict[str, object], error: str
) -> None:
    write(workspace, {"README.md": "# x\n"})
    result = await manager.execute(call("analyze_project", **arguments))
    assert not result.ok and error in (result.error or "")


async def test_version_control_comes_from_the_git_capability(
    make_service: MakeService, workspace: Path
) -> None:
    write(workspace, FASTAPI)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", "init", "-q", "-b", "trunk"], cwd=workspace, check=True)
    subprocess.run([*git, "add", "."], cwd=workspace, check=True)
    subprocess.run([*git, "commit", "-q", "-m", "init"], cwd=workspace, check=True)
    settings = make_settings(fs_workspace_root=workspace)
    from app.capabilities.filesystem import build_filesystem_service

    files = build_filesystem_service(settings)
    service = make_service(git=build_git_service(settings, files.validator))
    vcs = (await service.model()).vcs
    assert vcs is not None and (vcs.root, vcs.branch, vcs.detached) == (".", "trunk", False)
    assert vcs.head is not None and len(vcs.head) == 7


async def test_version_control_is_empty_outside_a_repository(
    make_service: MakeService, workspace: Path
) -> None:
    write(workspace, FASTAPI)
    settings = make_settings(fs_workspace_root=workspace)
    from app.capabilities.filesystem import build_filesystem_service

    service = make_service(git=build_git_service(settings, build_filesystem_service(settings).validator))
    assert (await service.model()).vcs is None


async def test_summary_names_build_tools_and_type_checkers(manager: ToolManager, workspace: Path) -> None:
    write(
        workspace,
        FASTAPI
        | {
            "pyproject.toml": FASTAPI["pyproject.toml"]
            + '[build-system]\nbuild-backend = "hatchling.build"\n'
        },
    )
    summary = (await manager.execute(call("summarize_project"))).output["summary"]
    assert "Build tools: Docker, Hatch." in summary
    assert "Quality tools: pytest, Ruff, mypy." in summary


async def test_runtime_dependencies_come_first(manager: ToolManager, workspace: Path) -> None:
    write(
        workspace,
        {
            "pyproject.toml": '[project]\nname = "x"\ndependencies = ["zeta"]\n'
            '[project.optional-dependencies]\nextra = ["alpha"]\n'
        },
    )
    output = (await manager.execute(call("detect_dependencies", include_dev=False))).output
    assert [(d["name"], d["scope"]) for d in output["dependencies"]] == [
        ("zeta", "runtime"),
        ("alpha", "optional"),
    ]
