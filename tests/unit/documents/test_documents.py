"""The documents capability: saved outside the project, owner-only, redacted, listed (R9)."""

from pathlib import Path

from app.tools import ToolRequest
from tests.conftest import make_settings
from tests.unit.architect.conftest import tool_manager


async def test_save_and_list_outside_the_project(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    settings = make_settings(
        fs_workspace_root=workspace, documents_dir=tmp_path / "docs", documents_max_bytes=2048
    )
    tools = tool_manager(settings)
    saved = await tools.execute(
        ToolRequest(
            tool_name="save_document",
            arguments={
                "kind": "design",
                "title": "Refunds / v1",
                "content": "# Design\napi_key = sk-proj-ABCDEFGHIJKLMNOPQRSTUV123",
            },
        )
    )
    assert saved.ok, saved.error
    location = Path(saved.output["location"])
    assert location.is_relative_to(tmp_path / "docs") and not location.is_relative_to(workspace)
    assert location.name.endswith("-design-refunds-v1.md") and saved.output["redacted"] == 1
    text = location.read_text()
    assert "sk-proj" not in text and "[REDACTED]" in text and "kind: design" in text.splitlines()[0]
    assert location.stat().st_mode & 0o777 == 0o600 and location.parent.stat().st_mode & 0o777 == 0o700
    await tools.execute(
        ToolRequest(tool_name="save_document", arguments={"kind": "note", "title": "n", "content": "x"})
    )
    listed = await tools.execute(ToolRequest(tool_name="list_documents", arguments={"kind": "design"}))
    assert [d["title"] for d in listed.output["documents"]] == ["Refunds / v1"]
    assert len((await tools.execute(ToolRequest(tool_name="list_documents"))).output["documents"]) == 2
    too_big = await tools.execute(
        ToolRequest(tool_name="save_document", arguments={"title": "big", "content": "x" * 5000})
    )
    assert not too_big.ok and "limit is 2048" in (too_big.error or "")
    assert list(workspace.iterdir()) == []  # the project never changes
