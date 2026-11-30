"""Planning tools through the tool system, on a real workspace: registration, the 5 tools, the plan
store, errors, and proof that planning changes nothing (AC-1, SC-003)."""

import subprocess
from pathlib import Path

import pytest

from app.capabilities.filesystem import build_filesystem_service
from app.capabilities.planning import build_planner, build_planning_capability, to_context
from app.capabilities.project import build_project_service
from app.container import build_capabilities, build_local_tools
from app.tools import ToolManager, ToolRegistry, ToolRequest
from app.tools.adapters import LocalToolAdapter
from tests.conftest import FakeProvider, fake_llm, make_settings
from tests.unit.planning.samples import AUTH_QUESTION, llm_answer
from tests.unit.project.conftest import write
from tests.unit.project.samples import DJANGO as DJANGO_FILES

TOOL_NAMES = ["analyze_request", "create_plan", "estimate_complexity", "explain_plan", "validate_plan"]


def snapshot(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    root = tmp_path / "workspace"
    write(root, DJANGO_FILES)
    return root


def manager_for(workspace: Path, *replies: str) -> ToolManager:
    settings = make_settings(fs_workspace_root=workspace)
    files = build_filesystem_service(settings)
    llm = FakeProvider(fake_llm(*replies)) if replies else None
    planner = build_planner(settings, llm=llm, project=build_project_service(settings, files))
    capability = build_planning_capability(planner)
    return ToolManager(ToolRegistry(LocalToolAdapter(t) for t in capability.tools))


def call(name: str, **arguments: object) -> ToolRequest:
    return ToolRequest(tool_name=name, arguments=arguments, call_id=name)


def test_the_capability_is_registered_with_every_other(tmp_path: Path) -> None:
    settings = make_settings(fs_workspace_root=tmp_path, planning_use_llm=False)
    names = [t.name for t in build_local_tools(settings)]
    assert set(TOOL_NAMES) <= set(names) and len(names) == len(set(names))
    planning = next(c for c in build_capabilities(settings) if c.name == "planning")
    assert sorted(t.name for t in planning.tools) == TOOL_NAMES and "requires_approval" in planning.prompt


async def test_plans_come_from_the_real_project_and_change_nothing(workspace: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=workspace, check=True)
    before = snapshot(workspace)
    manager = manager_for(workspace, llm_answer(questions=[AUTH_QUESTION]), llm_answer())

    asking = await manager.execute(call("create_plan", request="ajoute l'authentification"))
    assert asking.ok and asking.output["status"] == "needs_clarification"
    plan = (
        await manager.execute(
            call("create_plan", request="ajoute l'authentification", answers={"Q1": "token (JWT)"})
        )
    ).output
    assert plan["status"] == "ready"
    assert plan["context"]["frameworks"][0]["name"] == "Django"
    run_tests = next(t for t in plan["tasks"] if t["key"] == "run-tests")
    assert run_tests["description"] == "Run `python manage.py test`."

    assert snapshot(workspace) == before  # SC-003: planning changed no file (and .git is untouched)


async def test_explain_estimate_and_validate(workspace: Path) -> None:
    manager = manager_for(workspace)
    plan = (await manager.execute(call("create_plan", request="refactor the polls views"))).output
    explanation = (await manager.execute(call("explain_plan", plan_id=plan["plan_id"]))).output
    assert (
        explanation["plan_id"] == plan["plan_id"] and "Strategy 'refactoring'" in explanation["explanation"]
    )
    assert "[needs your approval]" in explanation["explanation"]
    report = (await manager.execute(call("validate_plan", plan_id=plan["plan_id"]))).output
    assert report == {"valid": True, "errors": [], "warnings": []}
    estimate = (await manager.execute(call("estimate_complexity", request="refactor the polls views"))).output
    assert estimate["plan_id"] == plan["plan_id"] and estimate["estimate"]["complexity"] in ("medium", "high")
    assert len(estimate["tasks"]) == len(plan["tasks"])
    analysis = (await manager.execute(call("analyze_request", request="refactor the polls views"))).output
    assert analysis["kind"] == "refactoring" and analysis["interpreter"] == "rules"


async def test_validate_a_plan_edited_by_hand(workspace: Path) -> None:
    manager = manager_for(workspace)
    plan = (await manager.execute(call("create_plan", request="refactor the polls views"))).output
    plan["tasks"][0]["depends_on"] = [plan["tasks"][-1]["id"]]  # creates a cycle
    report = (await manager.execute(call("validate_plan", plan=plan))).output
    assert not report["valid"] and "cycle" in {e["code"] for e in report["errors"]}


@pytest.mark.parametrize(
    ("name", "arguments", "error"),
    [
        ("create_plan", {"request": ""}, "The request is empty"),
        ("create_plan", {"request": "add a page", "path": "../"}, "is not a project folder"),
        ("explain_plan", {"plan_id": "nope"}, "No plan 'nope'"),
        ("validate_plan", {}, "exactly one of 'plan_id' or 'plan'"),
    ],
)
async def test_errors_are_readable(
    workspace: Path, name: str, arguments: dict[str, object], error: str
) -> None:
    result = await manager_for(workspace).execute(call(name, **arguments))
    assert not result.ok and error in (result.error or "")


async def test_context_is_built_from_the_project_model(workspace: Path) -> None:
    settings = make_settings(fs_workspace_root=workspace)
    model = await build_project_service(settings, build_filesystem_service(settings)).model()
    context = to_context(model)
    assert context.frameworks[0].name == "Django" and context.command("test") == "python manage.py test"
    assert context.languages == ["Python"] and context.fingerprint == model.fingerprint
