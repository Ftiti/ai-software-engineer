"""The platform's filesystem capability served over MCP, used by the platform's own MCP client: same
tools, same refusals, read-only hints (US5, SC-005)."""

import sys
from pathlib import Path

from app.container import build_components, build_mcp_manager
from app.mcp import ServerSpec, ServerStatus, StdioTransport
from app.mcp.servers.base import served
from tests.conftest import make_settings
from tests.unit.mcp.conftest import settings


async def test_filesystem_server_over_stdio(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "notes.md").write_text("hello from the workspace")
    (workspace / ".env").write_text("SECRET=1")
    mcp = build_mcp_manager(settings(mcp_connect_timeout=30, mcp_request_timeout=10), sources=[])
    view = await mcp.add_server(
        ServerSpec(
            name="pfs",
            transport=StdioTransport(
                command=sys.executable,
                args=["-m", "app.mcp.servers.filesystem"],
                env={"FS_WORKSPACE_ROOT": str(workspace)},
                cwd=str(tmp_path),  # no .env of the repository is read by the server
            ),
            trust_read_only_hints=True,
        )
    )
    try:
        assert view.status is ServerStatus.READY, view.error
        assert view.info is not None and view.info.name == "platform-filesystem"
        tools = {t.name: t for t in mcp.tools("pfs")}
        assert set(tools) == {"list_files", "read_file", "write_file", "create_file", "delete_file"}
        assert tools["read_file"].read_only and not tools["write_file"].read_only
        read = await mcp.call("pfs_read_file", {"path": "notes.md"})
        assert not read.is_error and "hello from the workspace" in read.text
        secret = await mcp.call("pfs_read_file", {"path": ".env"})
        assert secret.is_error and "SECRET" not in secret.text
        outside = await mcp.call("pfs_read_file", {"path": "../../etc/passwd"})
        assert outside.is_error and "outside" in outside.text
    finally:
        await mcp.stop()


async def test_served_tools_keep_their_flags_and_errors(tmp_path: Path) -> None:
    built = build_components(make_settings(fs_workspace_root=tmp_path))
    filesystem = next(c for c in built.capabilities if c.name == "filesystem")
    tools = {t.name: served(t) for t in filesystem.tools}
    assert tools["list_files"].read_only and not tools["delete_file"].read_only
    text, is_error = await tools["read_file"].call({"path": "missing.txt"})
    assert is_error and "missing.txt" in text
    text, is_error = await tools["read_file"].call({})
    assert is_error and "Invalid arguments" in text
