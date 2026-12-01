"""The 4 memory tools through the tool system, registration and readable errors (FR-012)."""

from pathlib import Path

import pytest

from app.capabilities.filesystem import build_filesystem_service
from app.capabilities.memory import build_memory_capability
from app.capabilities.project import build_project_service
from app.container import build_capabilities, build_local_tools
from app.memory import MemoryEngine
from app.tools import ToolManager, ToolRegistry, ToolRequest
from app.tools.adapters import LocalToolAdapter
from tests.conftest import make_settings

TOOL_NAMES = ["forget", "recall", "remember", "summarize_memory"]


@pytest.fixture
def tools(engine: MemoryEngine, tmp_path: Path) -> ToolManager:
    workspace = tmp_path / "workspace"
    (workspace / "shop").mkdir(parents=True)
    (workspace / "shop" / "pyproject.toml").write_text('[project]\nname = "shop"\n')
    settings = make_settings(fs_workspace_root=workspace)
    files = build_filesystem_service(settings)
    capability = build_memory_capability(engine, build_project_service(settings, files), files)
    return ToolManager(ToolRegistry(LocalToolAdapter(t) for t in capability.tools))


def call(name: str, **arguments: object) -> ToolRequest:
    return ToolRequest(tool_name=name, arguments=arguments, call_id=name)


def test_registered_without_creating_the_memory_folder(tmp_path: Path) -> None:
    settings = make_settings(fs_workspace_root=tmp_path, memory_dir=tmp_path / "memory")
    names = [t.name for t in build_local_tools(settings)]
    assert set(TOOL_NAMES) <= set(names) and len(names) == len(set(names))
    memory = next(c for c in build_capabilities(settings) if c.name == "memory")
    assert sorted(t.name for t in memory.tools) == TOOL_NAMES and "recall" in memory.prompt
    assert not (tmp_path / "memory").exists()  # the database is opened on first use only


def test_disabled_memory_registers_nothing(tmp_path: Path) -> None:
    settings = make_settings(fs_workspace_root=tmp_path, memory_enabled=False)
    assert not set(TOOL_NAMES) & {t.name for t in build_local_tools(settings)}


async def test_remember_recall_summarize_forget(tools: ToolManager) -> None:
    stored = (
        await tools.execute(
            call(
                "remember",
                content="We use PostgreSQL as the database, password=hunter22",
                subject="database",
                path="shop",
            )
        )
    ).output
    assert stored["kind"] == "decision" and "hunter22" not in stored["content"]
    await tools.execute(call("remember", content="Answer in French", type="long_term", kind="preference"))
    found = (await tools.execute(call("recall", query="which database?", path="shop"))).output
    assert found["hits"][0]["item"]["id"] == stored["id"]
    elsewhere = (await tools.execute(call("recall", query="which database?", types=["project"]))).output
    assert elsewhere["hits"] == []  # another project (the workspace root) does not see it
    summary = (await tools.execute(call("summarize_memory", type="project", path="shop"))).output
    assert summary["covered"] == 1 and "PostgreSQL" in summary["text"]
    assert (await tools.execute(call("forget", id=stored["id"]))).output == {
        "id": stored["id"],
        "deleted": True,
    }
    gone = (await tools.execute(call("recall", query="which database?", path="shop"))).output
    assert gone["hits"] == []


@pytest.mark.parametrize(
    ("name", "arguments", "error"),
    [
        ("forget", {"id": "unknown"}, "No memory"),
        ("remember", {"content": "x", "type": "long_term", "kind": "decision"}, "accepts kinds"),
        ("remember", {"content": "x", "path": "../"}, "outside the workspace"),
        ("recall", {"query": "x", "k": 500}, "at most"),
        ("remember", {"content": ""}, "Invalid arguments"),
    ],
)
async def test_errors_are_readable(
    tools: ToolManager, name: str, arguments: dict[str, object], error: str
) -> None:
    result = await tools.execute(call(name, **arguments))
    assert not result.ok and error in (result.error or "")
