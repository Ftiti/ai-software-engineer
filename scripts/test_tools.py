"""Manual check of the tool pipeline on the real workspace (FS_WORKSPACE_ROOT, default: here).

Builds the tool manager exactly like the application (capability tools + MCP tools), lists
the tools, then runs safe requests (files, code intelligence, terminal, git, project understanding),
including refused ones.

Usage:
    uv run python scripts/test_tools.py            # every demo request
    uv run python scripts/test_tools.py project    # project understanding only, full summary
"""

import asyncio
import json
import sys

from app.config import get_settings
from app.container import build_tool_manager
from app.tools import ToolRequest

DEMO_REQUESTS = [
    ToolRequest(tool_name="list_files", arguments={"path": "."}),
    ToolRequest(tool_name="read_file", arguments={"path": "pyproject.toml"}),
    ToolRequest(tool_name="read_file", arguments={"path": ".env"}),  # secret: refused
    ToolRequest(tool_name="read_file", arguments={"path": "../../etc/passwd"}),  # outside: refused
    ToolRequest(tool_name="write_file", arguments={"path": ".git/HEAD", "content": "x"}),  # protected
    ToolRequest(tool_name="read_file", arguments={"path": "does/not/exist.py"}),
    ToolRequest(tool_name="analyze_code", arguments={}),
    ToolRequest(tool_name="find_class", arguments={"query": "ToolManager"}),
    ToolRequest(
        tool_name="find_definition", arguments={"name": "BaseTool", "path": "app/capabilities/base.py"}
    ),
    ToolRequest(tool_name="class_hierarchy", arguments={"name": "LLMProvider"}),
    ToolRequest(tool_name="module_dependencies", arguments={"path": "app/tools/manager.py"}),
    ToolRequest(tool_name="analyze_file", arguments={"path": "README.md"}),  # unsupported language
    ToolRequest(tool_name="execute_command", arguments={"command": "python3 --version"}),
    ToolRequest(tool_name="run_pytest", arguments={"args": ["-q", "tests/unit/test_settings.py"]}),
    ToolRequest(tool_name="execute_command", arguments={"command": "rm -rf app"}),  # blacklist: refused
    ToolRequest(tool_name="execute_command", arguments={"command": "cat .env"}),  # not whitelisted
    ToolRequest(tool_name="execute_command", arguments={"command": "ls ../.."}),  # outside: refused
    ToolRequest(tool_name="execute_command", arguments={"command": "git status"}),  # git: own capability
    ToolRequest(tool_name="git_status", arguments={}),
    ToolRequest(tool_name="git_log", arguments={"limit": 3}),
    ToolRequest(tool_name="git_branch", arguments={}),
    ToolRequest(tool_name="git_remote", arguments={}),  # credentials masked
    ToolRequest(tool_name="git_show", arguments={"path": ".env"}),  # secret: refused
    ToolRequest(tool_name="git_diff", arguments={"ref": "--output=/tmp/x"}),  # option injection: refused
    ToolRequest(tool_name="git_restore", arguments={"paths": ["."]}),  # whole repository: refused
    ToolRequest(tool_name="git_push", arguments={}),  # not registered (push disabled)
]
PROJECT_REQUESTS = [
    ToolRequest(tool_name="summarize_project", arguments={}),
    ToolRequest(tool_name="detect_framework", arguments={}),
    ToolRequest(tool_name="detect_language", arguments={}),
    ToolRequest(tool_name="detect_architecture", arguments={}),
    ToolRequest(tool_name="detect_dependencies", arguments={"include_dev": False}),
    ToolRequest(tool_name="detect_entrypoints", arguments={}),
    ToolRequest(tool_name="analyze_project", arguments={"path": "app/tools"}),  # climbs to the root, cached
    ToolRequest(tool_name="analyze_project", arguments={"path": "../"}),  # outside: refused
]


def summarize(output: object, limit: int = 160) -> str:
    text = json.dumps(output, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + "…"


async def main(argv: list[str]) -> int:
    only_project = argv[1:] == ["project"]
    requests = PROJECT_REQUESTS if only_project else DEMO_REQUESTS + PROJECT_REQUESTS
    settings = get_settings()
    manager = await build_tool_manager(settings)

    print(f"Workspace: {settings.fs_workspace_root.resolve()}  (read-only: {settings.fs_read_only})")
    print("Registered tools:")
    for spec in manager.list_tools():
        print(f"  [{spec.source:5}] {spec.name:17} {spec.description}")

    print("\nResults:")
    for request, result in zip(requests, await manager.execute_many(requests), strict=True):
        arguments = ", ".join(f"{key}={value!r}" for key, value in request.arguments.items())
        if only_project and request.tool_name == "summarize_project" and result.ok:
            print(f"  {request.tool_name}()\n{result.output['summary']}")
            continue
        status = (
            f"ok    {summarize(result.output, 400 if only_project else 160)}"
            if result.ok
            else f"ERROR {result.error}"
        )
        print(f"  {request.tool_name}({arguments})\n      {status}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv)))
