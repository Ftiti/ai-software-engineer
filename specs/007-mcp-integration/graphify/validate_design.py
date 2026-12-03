"""Validate the MCP Integration design against the Graphify knowledge graph of the code base.

Graphify extracts every import, call and inheritance edge from the real source (AST). This script reads
``graphify-out/graph.json`` and:

1. prints the module dependency diagram (Mermaid) of the components the design plugs into (``--as-is``);
2. checks the design's assumptions:
   - EXISTING: dependencies the design relies on must exist now;
   - FORBIDDEN: dependency paths that must never exist (the MCP core is ``app/mcp`` minus ``servers/``,
     which are entry points built by the composition root);
   - PLANNED / FORBIDDEN_DIRECT / FORBIDDEN_AFTER: what the implementation must (not) create, and the
     paths it must remove (``--phase implemented``).

Usage (from the repository root, after ``graphify update .``):
    PY=$(cat graphify-out/.graphify_python)
    SCRIPT=specs/007-mcp-integration/graphify/validate_design.py
    $PY $SCRIPT                        # design phase
    $PY $SCRIPT --as-is                # current dependency diagram (Mermaid)
    $PY $SCRIPT --phase implemented    # after implementation
"""

import argparse
import json
import sys
from collections import defaultdict, deque
from pathlib import Path

GRAPH = Path("graphify-out/graph.json")
DEPENDENCY_RELATIONS = {"imports", "imports_from", "calls", "inherits", "uses", "references", "re_exports"}
MCP = "app/mcp"
SERVERS = "app/mcp/servers"
PROVIDER = "app/providers/mcp"
# Sources of FORBIDDEN rules skip these files (entry points wired by the composition root).
EXCLUDED_SOURCES = (SERVERS,)

# (from, to, why): "from" depends on "to" (file or package prefix).
EXISTING = [
    ("app/container.py", PROVIDER, "composition root builds the MCP client today"),
    ("app/tools/manager.py", "app/tools/registry.py", "ToolManager executes registered adapters"),
    ("app/runtime/dispatcher.py", "app/tools", "the runtime reaches tools through ToolManager only"),
    ("app/runtime/runtime.py", "app/runtime/events.py", "the event bus to share"),
    ("app/container.py", "app/capabilities/filesystem", "capability tools the platform servers will serve"),
    ("app/capabilities/base.py", "app/tools", "capability tools are BaseTools (read_only flag)"),
]
# Exists before the implementation only: what the design moves away (checked in the design phase).
EXISTING_BEFORE = [
    ("app/tools/adapters/mcp.py", PROVIDER, "MCP tool adapter to move into the MCP layer"),
]
PLANNED = [
    (f"{MCP}/manager.py", f"{MCP}/discovery.py", "servers come from discovery sources"),
    (f"{MCP}/manager.py", f"{MCP}/registry.py", "servers, tools, versions, health"),
    (f"{MCP}/manager.py", f"{MCP}/router.py", "requests are routed"),
    (f"{MCP}/manager.py", f"{MCP}/health.py", "heartbeat and status"),
    (f"{MCP}/manager.py", f"{MCP}/events.py", "event-driven"),
    (f"{MCP}/router.py", f"{MCP}/client.py", "route to a server client"),
    (f"{MCP}/client.py", f"{MCP}/session.py", "persistent session"),
    (f"{MCP}/client.py", f"{MCP}/serializer.py", "results normalised"),
    (f"{MCP}/session.py", f"{MCP}/transport.py", "sessions depend on the transport abstraction"),
    (f"{MCP}/session.py", f"{MCP}/authentication.py", "credentials at connect time"),
    (f"{MCP}/session.py", PROVIDER, "protocol sessions through the connector contract"),
    (f"{MCP}/discovery.py", f"{PROVIDER}/config.py", "server files are read by the provider"),
    (f"{MCP}/transports/stdio.py", f"{MCP}/transport.py", "stdio implements the abstraction"),
    (f"{MCP}/transports/http.py", f"{MCP}/transport.py", "HTTP implements the abstraction"),
    (f"{MCP}/transports/websocket.py", f"{MCP}/transport.py", "WebSocket implements the abstraction"),
    (f"{MCP}/tools.py", "app/tools", "MCP tools are tool adapters"),
    (f"{MCP}/events.py", "app/utils/events.py", "shared event bus"),
    ("app/runtime/events.py", "app/utils/events.py", "shared event bus"),
    (f"{SERVERS}/base.py", PROVIDER, "served through the provider's tool server"),
    (f"{SERVERS}/base.py", "app/container.py", "servers reuse the composition root (no duplicated tools)"),
    ("app/container.py", MCP, "composition root builds the MCP manager"),
]
# (from, to, why): no dependency path (direct or transitive) may exist.
FORBIDDEN = [
    ("app/tools", MCP, "the tool system does not know MCP"),
    ("app/runtime", MCP, "the runtime sees MCP tools through ToolManager only"),
    ("app/runtime", PROVIDER, "the runtime never talks MCP"),
    ("app/planning", MCP, "the planner knows capabilities by name"),
    ("app/knowledge", MCP, "engines do not know MCP"),
    ("app/memory", MCP, "engines do not know MCP"),
    ("app/agents", MCP, "future agents use ToolManager"),
    ("app/providers", MCP, "providers depend on nothing above them"),
    (MCP, "app/capabilities", "the MCP core knows no capability (servers/ excepted)"),
    (MCP, "app/runtime", "the MCP layer does not know who calls tools"),
    (MCP, "app/planning", "independent of the planner"),
    (MCP, "app/agents", "independent of agents"),
    (MCP, "app/providers/filesystem", "no file access: discovery reads files through the provider"),
]
FORBIDDEN_DIRECT = [
    (f"{MCP}/registry.py", "app/providers", "the registry is pure data"),
    (f"{MCP}/schemas.py", "app/providers", "schemas are pure data"),
    (f"{MCP}/health.py", "app/providers", "health is pure logic"),
    (f"{MCP}/router.py", PROVIDER, "routing goes through server clients"),
    (f"{MCP}/serializer.py", PROVIDER, "serialisation works on plain records"),
    (f"{MCP}/authentication.py", PROVIDER, "authentication produces credentials, not connections"),
    (PROVIDER, "app/tools", "the provider knows no tool system"),
]
# Paths that exist today and must be gone after the implementation.
FORBIDDEN_AFTER = [
    ("app/tools", PROVIDER, "the tool system ⇄ MCP provider cycle is removed"),
]
AS_IS_PACKAGES = [
    "app/agents",
    "app/orchestration",
    "app/runtime",
    "app/tools",
    "app/capabilities/base.py",
    "app/capabilities",
    "app/planning",
    "app/knowledge",
    "app/memory",
    PROVIDER,
    "app/providers/llm",
    "app/config",
    "app/utils",
    "app/container.py",
]


def load_module_graph() -> dict[str, set[str]]:
    """file -> files it depends on (app/ only, self-loops removed)."""
    data = json.loads(GRAPH.read_text(encoding="utf-8"))
    file_of = {n["id"]: n.get("source_file") for n in data["nodes"]}
    graph: dict[str, set[str]] = defaultdict(set)
    for edge in data["links"]:
        if edge.get("relation") not in DEPENDENCY_RELATIONS:
            continue
        source = edge.get("source_file") or file_of.get(edge["source"])
        target = file_of.get(edge["target"])
        if source and target and source != target and source.startswith("app/") and target.startswith("app/"):
            graph[source].add(target)
    return graph


def under(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix.rstrip("/") + "/")


def direct(graph: dict[str, set[str]], src: str, dst: str) -> list[tuple[str, str]]:
    return [(a, b) for a, targets in graph.items() if under(a, src) for b in targets if under(b, dst)]


def path_between(graph: dict[str, set[str]], src: str, dst: str) -> list[str] | None:
    starts = [f for f in graph if under(f, src) and not any(under(f, x) for x in EXCLUDED_SOURCES)]
    parent: dict[str, str | None] = dict.fromkeys(starts)
    queue = deque(starts)
    while queue:
        current = queue.popleft()
        if under(current, dst) and not under(current, src):
            chain = [current]
            while (previous := parent[chain[-1]]) is not None:
                chain.append(previous)
            return chain[::-1]
        for nxt in graph.get(current, ()):
            if nxt not in parent:
                parent[nxt] = current
                queue.append(nxt)
    return None


def as_is(graph: dict[str, set[str]]) -> str:
    def group(path: str) -> str | None:
        return next((p for p in AS_IS_PACKAGES if under(path, p)), None)

    present = {g for a, ts in graph.items() for f in (a, *ts) if (g := group(f))}
    packages = [p for p in AS_IS_PACKAGES if p in present]
    edges = sorted(
        {
            (g1, g2)
            for a, ts in graph.items()
            for b in ts
            if (g1 := group(a)) and (g2 := group(b)) and g1 != g2
        }
    )
    ids = {p: p.removeprefix("app/").replace("/", "_").replace(".", "_") for p in packages}
    lines = ["flowchart TD"] + [f'    {ids[p]}["{p}"]' for p in packages]
    lines += [f"    {ids[a]} --> {ids[b]}" for a, b in edges]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=["design", "implemented"], default="design")
    parser.add_argument("--as-is", action="store_true", help="print the current dependency diagram")
    args = parser.parse_args()
    graph = load_module_graph()
    if args.as_is:
        print(as_is(graph))
        return 0

    failures = 0
    checks = [("EXISTING", EXISTING)] + (
        [("PLANNED", PLANNED)]
        if args.phase == "implemented"
        else [("EXISTING (moved by the design)", EXISTING_BEFORE)]
    )
    for title, rules in checks:
        print(f"## {title}: dependency must exist")
        for src, dst, why in rules:
            found = direct(graph, src, dst)
            failures += not found
            print(
                f"- [{'x' if found else ' '}] {src} -> {dst} ({why})"
                + (f": {found[0][0]} -> {found[0][1]}" if found else ": MISSING")
            )
    print("## FORBIDDEN: no dependency path may exist")
    for src, dst, why in FORBIDDEN:
        chain = path_between(graph, src, dst)
        failures += chain is not None
        print(
            f"- [{' ' if chain else 'x'}] {src} -/-> {dst} ({why})"
            + (f": VIOLATION {' -> '.join(chain)}" if chain else "")
        )
    if args.phase == "implemented":
        print("## FORBIDDEN_AFTER: paths the implementation removes")
        for src, dst, why in FORBIDDEN_AFTER:
            chain = path_between(graph, src, dst)
            failures += chain is not None
            print(
                f"- [{' ' if chain else 'x'}] {src} -/-> {dst} ({why})"
                + (f": VIOLATION {' -> '.join(chain)}" if chain else "")
            )
        print("## FORBIDDEN (direct)")
        for src, dst, why in FORBIDDEN_DIRECT:
            found = direct(graph, src, dst)
            failures += bool(found)
            print(
                f"- [{' ' if found else 'x'}] {src} -/-> {dst} ({why})"
                + (f": VIOLATION {found[0]}" if found else "")
            )
    verdict = "OK" if not failures else f"{failures} FAILED"
    edges = sum(len(targets) for targets in graph.values())
    print(f"\n{verdict} ({edges} module edges, {len(graph)} modules)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
