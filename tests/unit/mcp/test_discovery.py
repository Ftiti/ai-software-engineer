"""Discovery: project file, personal folder, platform servers; precedence; no list in the code (FR-001)."""

import json
from pathlib import Path

from app.mcp import (
    ConfigFileSource,
    DirectorySource,
    PlatformServersSource,
    ServerOrigin,
    discover_all,
)
from app.mcp.transports import StdioTransport


def write(path: Path, data: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    return path


async def test_project_file(tmp_path: Path) -> None:
    path = write(
        tmp_path / "mcp_servers.json",
        {
            "mcpServers": {
                "docs": {
                    "url": "https://docs/mcp",
                    "auth": {"type": "api_key", "env": "DOCS_TOKEN"},
                    "capability": "knowledge",
                    "minVersion": "1.2",
                    "trustReadOnlyHints": True,
                    "timeout": 9,
                    "alwaysAllow": ["x"],
                    "colour": "blue",
                },
                "old": {"command": "srv", "disabled": True},
                "bad": {"url": "http://x", "headers": {"Authorization": "Bearer abc"}},
                "my server!": {"command": "srv"},
            }
        },
    )
    found = await ConfigFileSource(path).discover()
    by_name = {s.name: s for s in found.specs}
    assert set(by_name) == {"docs", "old", "my_server_"}
    docs = by_name["docs"]
    assert (docs.origin, docs.capability, docs.min_version, docs.request_timeout) == (
        ServerOrigin.CONFIG_FILE,
        "knowledge",
        "1.2",
        9,
    )
    assert docs.trust_read_only_hints and docs.auth.env == "DOCS_TOKEN" and docs.source == str(path)
    assert not by_name["old"].enabled
    joined = " | ".join(found.warnings)
    assert "unknown keys ignored: ['colour']" in joined and "'Authorization'" in joined
    assert "'my server!' was normalised to 'my_server_'" in joined
    assert (await ConfigFileSource(tmp_path / "absent.json").discover()).specs == []


async def test_personal_folder_one_server_per_file(tmp_path: Path) -> None:
    folder = tmp_path / "mcp.d"
    write(folder / "echo.json", {"command": "python", "args": ["echo.py"]})
    write(folder / "team.json", {"mcpServers": {"wiki": {"url": "https://wiki/mcp"}}})
    (folder / "broken.json").write_text("{nope")
    (folder / "notes.txt").write_text("ignored")
    found = await DirectorySource(folder).discover()
    assert sorted(s.name for s in found.specs) == ["echo", "wiki"]
    assert all(s.origin is ServerOrigin.CONFIG_DIR for s in found.specs)
    assert len(found.warnings) == 1 and "broken.json" in found.warnings[0]
    assert (await DirectorySource(tmp_path / "none").discover()).specs == []


async def test_platform_servers_are_found_by_scanning() -> None:
    found = await PlatformServersSource(python="/usr/bin/python3").discover()
    by_name = {s.name: s for s in found.specs}
    assert set(by_name) == {
        "platform-filesystem",
        "platform-git",
        "platform-terminal",
        "platform-knowledge",
        "platform-memory",
    }
    fs = by_name["platform-filesystem"]
    assert fs.role == "exposed" and fs.capability == "filesystem" and fs.origin is ServerOrigin.PLATFORM
    assert isinstance(fs.transport, StdioTransport)
    assert fs.transport.args == ["-m", "app.mcp.servers.filesystem"]


async def test_most_specific_source_wins(tmp_path: Path) -> None:
    write(
        tmp_path / "mcp_servers.json",
        {"mcpServers": {"platform-git": {"command": "mine"}, "docs": {"url": "http://a/mcp"}}},
    )
    write(tmp_path / "mcp.d" / "docs.json", {"url": "http://b/mcp"})
    specs, warnings = await discover_all(
        [
            PlatformServersSource(),
            ConfigFileSource(tmp_path / "mcp_servers.json"),
            DirectorySource(tmp_path / "mcp.d"),
        ]
    )
    assert specs["docs"].transport.describe() == "streamable_http: http://b/mcp"  # folder > file
    assert specs["platform-git"].origin is ServerOrigin.CONFIG_FILE  # file > platform
    assert len(warnings) == 2 and all("declared twice" in w for w in warnings)


async def test_fingerprints_follow_the_configuration(tmp_path: Path) -> None:
    path = write(tmp_path / "s.json", {"mcpServers": {"a": {"url": "http://a/mcp"}}})
    first = (await ConfigFileSource(path).discover()).specs[0].fingerprint
    write(path, {"mcpServers": {"a": {"url": "http://a/mcp", "timeout": 3}}})
    assert (await ConfigFileSource(path).discover()).specs[0].fingerprint != first
