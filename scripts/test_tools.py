"""Manual check of the tool pipeline on the real workspace (FS_WORKSPACE_ROOT, default: here).

Builds the tool manager exactly like the application (capability tools + MCP tools), lists
the tools, then runs safe requests (files, code intelligence, terminal, git, project understanding,
planning, knowledge, memory), including refused ones.

Usage:
    uv run python scripts/test_tools.py            # every demo request
    uv run python scripts/test_tools.py project    # project understanding only, full summary
    uv run python scripts/test_tools.py planning   # planner only (uses the configured LLM)
    uv run python scripts/test_tools.py knowledge  # index this repository, then search it
    uv run python scripts/test_tools.py memory     # remember, recall, compress a conversation, summarize
"""

import asyncio
import json
import sys
from typing import Any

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
PLANNING_REQUESTS = [
    ToolRequest(tool_name="analyze_request", arguments={"request": "ajoute un cache au tool manager"}),
    ToolRequest(tool_name="create_plan", arguments={"request": "add a cache to the tool manager"}),
    ToolRequest(tool_name="create_plan", arguments={"request": "migrate to the latest version"}),  # asks
    ToolRequest(
        tool_name="estimate_complexity", arguments={"request": "fix the crash when a tool times out"}
    ),
    ToolRequest(tool_name="create_plan", arguments={"request": ""}),  # empty: refused
]


def summarize(output: object, limit: int = 160) -> str:
    text = json.dumps(output, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + "…"


async def main(argv: list[str]) -> int:
    only_project = argv[1:] == ["project"]
    only_planning = argv[1:] == ["planning"]
    if only_planning:
        return await plan_demo()
    if argv[1:] == ["knowledge"]:
        return await knowledge_demo()
    if argv[1:] == ["memory"]:
        return await memory_demo()
    requests = PROJECT_REQUESTS if only_project else DEMO_REQUESTS + PROJECT_REQUESTS + PLANNING_REQUESTS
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


KNOWLEDGE_QUESTIONS = [
    "how are tools registered in the tool manager?",
    "ToolRegistry",
    "which commands are blocked in the terminal?",
    "how does the planner ask the developer for approval?",
]


async def knowledge_demo() -> int:
    """Indexes this repository (incrementally, call after call), then searches it. Nothing is changed in
    the project; the index lives in KNOWLEDGE_INDEX_DIR."""
    manager = await build_tool_manager(get_settings())
    for attempt in range(1, 60):
        result = await manager.execute(ToolRequest(tool_name="index_project", arguments={}))
        if not result.ok:
            print(f"index_project: ERROR {result.error}")
            return 1
        report = result.output
        print(
            f"index_project #{attempt}: indexed={report['indexed']} unchanged={report['unchanged']} "
            f"removed={report['removed']} skipped={len(report['skipped'])} ignored={report['ignored']} "
            f"embeddings={report['embeddings_computed']} complete={report['complete']} "
            f"({report['duration_seconds']}s)"
        )
        if report["complete"]:
            break
    for question in KNOWLEDGE_QUESTIONS:
        found = await manager.execute(
            ToolRequest(tool_name="search_knowledge", arguments={"query": question, "k": 3})
        )
        print(f"\nsearch_knowledge({question!r})")
        if not found.ok:
            print(f"  ERROR {found.error}")
            continue
        for item in found.output["results"]:
            print(
                f"  {item['rank']}. {item['citation']} [{item['kind']}] {item['section']} "
                f"score={item['score']}"
            )
    context = await manager.execute(
        ToolRequest(tool_name="retrieve_context", arguments={"query": "secret files", "max_chars": 1200})
    )
    if context.ok:
        print(
            f"\nretrieve_context('secret files'): {context.output['characters']} chars, "
            f"{context.output['citations']}"
        )
    return 0


async def memory_demo() -> int:
    """Remembers decisions (one with a secret), recalls them, records a 100-message conversation that gets
    compressed (LLM summary, extractive fallback), builds an agent context, then forgets everything it
    created. Memories live in MEMORY_DIR; nothing in the project is changed."""
    from app.capabilities.memory import build_memory_engine
    from app.memory import MemoryKind, MemoryType
    from app.providers.llm import create_llm_provider

    settings = get_settings()
    manager = await build_tool_manager(settings)
    created: list[str] = []

    async def run(name: str, **arguments: object) -> dict[str, object] | None:
        result = await manager.execute(ToolRequest(tool_name=name, arguments=arguments))
        print(f"\n{name}({', '.join(f'{k}={v!r}' for k, v in arguments.items())})")
        if not result.ok:
            print(f"  ERROR {result.error}")
            return None
        output: dict[str, object] = result.output
        return output

    for content, subject in [
        ("We use SQLite for the memory database", "memory database"),
        ("Secrets are redacted before storage, e.g. api_key = sk-demo1234567890abcdef", None),
        ("We use PostgreSQL for the memory database", "memory database"),  # supersedes the first
    ]:
        stored = await run("remember", content=content, subject=subject)
        if stored:
            created.append(str(stored["id"]))
            print(f"  stored {stored['id']}: {stored['content']}")
    found = await run("recall", query="which database stores the memory?", types=["project"], k=3)
    hits: list[dict[str, Any]] = found["hits"] if found else []  # type: ignore[assignment]
    for hit in hits:
        print(f"  {hit['score']:.3f} {hit['item']['content']}  {hit['reasons']}")
    if found and found.get("warnings"):
        print(f"  warnings: {found['warnings']}")

    engine = build_memory_engine(settings, llm=create_llm_provider(settings))
    session = "demo-session"
    report = None
    for i in range(100):
        content = "We decided to use uv for dependencies." if i == 10 else f"demo message {i}"
        recorded = await engine.record_message(session, "user" if i % 2 else "assistant", content)
        report = recorded.compression or report
    if report:
        print(
            f"\ncompression: summarized={report.summarized} kept={report.kept} method={report.method} "
            f"warnings={report.warnings}"
        )
    summary = await run("summarize_memory", session=session)
    if summary:
        print(f"  [{summary['method']}] covered={summary['covered']}\n  {str(summary['text'])[:400]}")
    context = await engine.context("memory database", session=session, max_chars=1500)
    print(f"\ncontext: {context.characters} chars, sections={context.sections}")

    conversation = await engine._manager.store_for(MemoryType.CONVERSATION).list(session)
    for memory_id in created + [m.id for m in conversation]:
        await engine.forget(memory_id)
    print(f"\ncleaned up {len(created) + len(conversation)} demo memories ({MemoryKind.MESSAGE} and others)")
    return 0


async def plan_demo() -> int:
    """Plans a few requests and explains the first plan. Nothing is executed or changed."""
    manager = await build_tool_manager(get_settings())
    for request in PLANNING_REQUESTS:  # one at a time: a local model on CPU serves one request at once
        result = await manager.execute(request)
        print(f"\n{request.tool_name}({request.arguments})")
        if not result.ok:
            print(f"  ERROR {result.error}")
            continue
        output = result.output
        if request.tool_name == "create_plan" and output["status"] == "ready":
            explained = await manager.execute(
                ToolRequest(tool_name="explain_plan", arguments={"plan_id": output["plan_id"]})
            )
            print(explained.output["explanation"] if explained.ok else explained.error)
        else:
            print("  " + summarize(output, 600))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv)))
