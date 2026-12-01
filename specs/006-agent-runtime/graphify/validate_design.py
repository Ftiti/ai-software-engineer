"""Validate the Agent Runtime design against the Graphify knowledge graph of the code base.

Graphify extracts every import, call and inheritance edge from the real source (AST). This script reads
``graphify-out/graph.json`` and:

1. prints the module dependency diagram (Mermaid) of the components the design plugs into (``--as-is``);
2. checks the design's assumptions:
   - EXISTING: dependencies the design relies on must exist now;
   - FORBIDDEN: dependency paths that must never exist;
   - PLANNED / FORBIDDEN_DIRECT: what the implementation must (not) create (``--phase implemented``).

Usage (from the repository root, after ``graphify update .``):
    PY=$(cat graphify-out/.graphify_python)
    SCRIPT=specs/006-agent-runtime/graphify/validate_design.py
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
RUNTIME = "app/runtime"
STORE = "app/providers/runtimestore"
CAPS = "app/capabilities"

# (from, to, why): "from" depends on "to" (file or package prefix).
EXISTING = [
    ("app/tools/manager.py", "app/tools/registry.py", "ToolManager: the gateway the tool loop calls"),
    ("app/providers/llm", "app/config", "LLM provider for the tool loop and the response"),
    (f"{CAPS}/planning/capability.py", "app/planning", "the planner the plan source adapts"),
    (f"{CAPS}/memory/capability.py", "app/memory", "the memory engine the memory adapters wrap"),
    (f"{CAPS}/knowledge/capability.py", "app/knowledge", "the knowledge engine the knowledge source wraps"),
    (f"{CAPS}/memory/scope.py", f"{CAPS}/project/identity.py", "shared project identity to reuse"),
    ("app/capabilities/base.py", "app/tools", "capability tools extend BaseTool (read_only flag)"),
    ("app/container.py", f"{CAPS}/planning", "composition root builds the planner"),
    ("app/container.py", "app/tools", "composition root builds the ToolManager"),
]
PLANNED = [
    (f"{RUNTIME}/runtime.py", f"{RUNTIME}/dispatcher.py", "operations go through the dispatcher"),
    (f"{RUNTIME}/runtime.py", f"{RUNTIME}/scheduler.py", "ready tasks"),
    (f"{RUNTIME}/runtime.py", f"{RUNTIME}/lifecycle.py", "state transitions"),
    (f"{RUNTIME}/runtime.py", f"{RUNTIME}/session.py", "one active execution per session"),
    (f"{RUNTIME}/runtime.py", f"{RUNTIME}/execution.py", "the record of the run"),
    (f"{RUNTIME}/runtime.py", f"{RUNTIME}/hooks.py", "lifecycle hooks"),
    (f"{RUNTIME}/lifecycle.py", f"{RUNTIME}/state.py", "the transition table"),
    (f"{RUNTIME}/lifecycle.py", f"{RUNTIME}/events.py", "StateChanged events"),
    (f"{RUNTIME}/dispatcher.py", f"{RUNTIME}/middleware.py", "every operation is wrapped"),
    (f"{RUNTIME}/execution.py", STORE, "history through the store contract"),
    (f"{RUNTIME}/handlers/tool_loop.py", "app/tools", "tools only through the tool system"),
    (f"{RUNTIME}/handlers/tool_loop.py", "app/providers/llm", "the LLM chooses the tools"),
    (f"{RUNTIME}/handlers/response.py", "app/providers/llm", "the final answer"),
    (f"{CAPS}/planning/runtime.py", RUNTIME, "planner adapted to the PlanSource port"),
    (f"{CAPS}/memory/runtime.py", RUNTIME, "memory adapted to ContextSource and recorded by events"),
    (f"{CAPS}/knowledge/runtime.py", RUNTIME, "knowledge adapted to ContextSource"),
    (
        f"{CAPS}/project/runtime.py",
        f"{CAPS}/project/identity.py",
        "project id shared with memory and knowledge",
    ),
    ("app/container.py", RUNTIME, "composition root builds the runtime"),
]
# (from, to, why): no dependency path (direct or transitive) may exist.
FORBIDDEN = [
    (RUNTIME, "app/capabilities", "the runtime knows ports, not capabilities"),
    (RUNTIME, "app/planning", "the planner is reached through PlanSource"),
    (RUNTIME, "app/knowledge", "knowledge is reached through ContextSource"),
    (RUNTIME, "app/memory", "memory is reached through ContextSource and events"),
    (RUNTIME, "app/agents", "future agents plug in as task handlers"),
    (RUNTIME, "app/orchestration", "independent of the chat graph"),
    (RUNTIME, "app/providers/filesystem", "no direct file access: tools only"),
    (RUNTIME, "app/providers/terminal", "no direct process: tools only"),
    (RUNTIME, "app/providers/git", "no direct git: tools only"),
    ("app/tools", RUNTIME, "the tool system does not know the runtime"),
    ("app/providers", RUNTIME, "providers depend on nothing above them"),
    ("app/planning", RUNTIME, "engines do not know who runs them"),
    ("app/knowledge", RUNTIME, "engines do not know who runs them"),
    ("app/memory", RUNTIME, "engines do not know who runs them"),
    ("app/orchestration", RUNTIME, "the chat graph is independent"),
]
FORBIDDEN_DIRECT = [
    (RUNTIME, f"{STORE}/sqlite.py", "the runtime never knows the concrete database"),
    (f"{RUNTIME}/state.py", "app/providers", "the state machine is pure"),
    (f"{RUNTIME}/context.py", "app/providers", "the context is pure data"),
    (f"{RUNTIME}/events.py", "app/providers", "events are pure data"),
    (f"{RUNTIME}/scheduler.py", "app/tools", "scheduling is pure"),
    (f"{RUNTIME}/scheduler.py", "app/providers", "scheduling is pure"),
    (STORE, "app/providers/memorystore", "provider families stay independent"),
    (f"{CAPS}/planning/tool.py", RUNTIME, "tools do not know the runtime"),
]
AS_IS_PACKAGES = [
    "app/agents",
    "app/orchestration",
    "app/tools",
    "app/capabilities/base.py",
    "app/capabilities/planning",
    "app/capabilities/memory",
    "app/capabilities/knowledge",
    "app/capabilities/project",
    "app/planning",
    "app/knowledge",
    "app/memory",
    "app/providers/llm",
    "app/providers/memorystore",
    "app/providers/mcp",
    "app/config",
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
    starts = [f for f in graph if under(f, src)]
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
    checks = [("EXISTING", EXISTING)] + ([("PLANNED", PLANNED)] if args.phase == "implemented" else [])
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
