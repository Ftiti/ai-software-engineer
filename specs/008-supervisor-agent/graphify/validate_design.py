"""Validate the Supervisor Agent design against the Graphify knowledge graph of the code base.

Graphify extracts every import, call and inheritance edge from the real source (AST). This script reads
``graphify-out/graph.json`` and:

1. prints the module dependency diagram (Mermaid) of the components the design plugs into (``--as-is``);
2. checks the design's assumptions:
   - EXISTING: dependencies the design relies on must exist now;
   - FORBIDDEN: dependency paths that must never exist;
   - PLANNED / FORBIDDEN_DIRECT: what the implementation must (not) create (``--phase implemented``).

Usage (from the repository root, after ``graphify update .``):
    PY=$(cat graphify-out/.graphify_python)
    SCRIPT=specs/008-supervisor-agent/graphify/validate_design.py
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
AGENTS = "app/agents"
SUP = "app/agents/supervisor"
BASE = "app/agents/base"
SPECIALISTS = [f"{AGENTS}/{name}" for name in ("architect", "coder", "tester", "reviewer")]
EXCLUDED_SOURCES: tuple[str, ...] = ()

# (from, to, why): "from" depends on "to" (file or package prefix).
EXISTING = [
    ("app/runtime/dispatcher.py", "app/runtime/ports.py", "task handlers are a Runtime port"),
    ("app/runtime/runtime.py", "app/runtime/hooks.py", "the after_planning hook exists"),
    ("app/runtime/handlers/tool_loop.py", "app/providers/llm", "the tool loop the agents will reuse"),
    ("app/runtime/events.py", "app/utils/events.py", "the bus the supervisor events will use"),
    (f"{BASE}/agent.py", "app/providers/llm", "the existing chat agent"),
    ("app/container.py", "app/runtime", "the composition root builds the Runtime"),
]
EXISTING_BEFORE: list[tuple[str, str, str]] = []
PLANNED = [
    (f"{SUP}/agent.py", f"{SUP}/coordinator.py", "one task: select, delegate, validate, retry"),
    (f"{SUP}/agent.py", f"{SUP}/registry.py", "plan review assigns registered agents"),
    (f"{SUP}/agent.py", f"{SUP}/reporter.py", "the final report"),
    (f"{SUP}/coordinator.py", f"{SUP}/selector.py", "agent selection"),
    (f"{SUP}/coordinator.py", f"{SUP}/dispatcher.py", "delegation"),
    (f"{SUP}/coordinator.py", f"{SUP}/monitor.py", "monitoring events"),
    (f"{SUP}/coordinator.py", f"{SUP}/scheduler.py", "shared deadline, per-agent slots"),
    (f"{SUP}/registry.py", f"{BASE}/specialist.py", "the registry holds agents by their contract"),
    (f"{SUP}/dispatcher.py", f"{BASE}/specialist.py", "delegation through the contract"),
    (f"{SUP}/selector.py", "app/providers/llm", "the LLM decides ambiguous selections"),
    (f"{SUP}/reporter.py", "app/providers/llm", "the report's narrative"),
    (f"{SUP}/agent.py", "app/runtime", "the Supervisor implements Runtime ports"),
    (f"{BASE}/specialist.py", "app/runtime/handlers/tool_loop.py", "agents reuse the Runtime's tool loop"),
    (f"{AGENTS}/coder", f"{BASE}/specialist.py", "the Coder declares a profile"),
    (f"{AGENTS}/tester", f"{BASE}/specialist.py", "the Tester declares a profile"),
    (f"{AGENTS}/reviewer", f"{BASE}/specialist.py", "the Reviewer declares a profile"),
    (f"{AGENTS}/architect", f"{BASE}/specialist.py", "the Architect declares a profile"),
    ("app/container.py", SUP, "the composition root builds the Supervisor"),
    ("app/container.py", f"{BASE}/discovery.py", "agents are discovered, not listed"),
]
# (from, to, why): no dependency path (direct or transitive) may exist.
FORBIDDEN = [
    *[(SUP, s, "the Supervisor is not coupled to any specific agent") for s in SPECIALISTS],
    *[(s, SUP, "agents do not know the Supervisor") for s in SPECIALISTS],
    (BASE, SUP, "the shared contract does not know the Supervisor"),
    (SUP, "app/capabilities", "the Supervisor orchestrates, it does not implement"),
    (SUP, "app/mcp", "tools (MCP included) are reached by agents through the Tool Manager"),
    (SUP, "app/planning", "the plan comes through the Runtime"),
    (SUP, "app/knowledge", "context comes through the Runtime"),
    (SUP, "app/memory", "context comes through the Runtime"),
    (SUP, "app/providers/filesystem", "the Supervisor never touches files"),
    (SUP, "app/providers/terminal", "the Supervisor never runs commands"),
    (SUP, "app/providers/git", "the Supervisor never touches git"),
    (AGENTS, "app/capabilities", "agents act through the tool system only"),
    (AGENTS, "app/mcp", "agents use MCP tools through the Tool Manager"),
    ("app/runtime", AGENTS, "the Runtime knows ports, not agents"),
    ("app/tools", AGENTS, "the tool system knows no agent"),
    ("app/planning", AGENTS, "the planner knows no agent"),
]
FORBIDDEN_DIRECT = [
    (SUP, "app/tools", "the Supervisor uses no tool itself"),
    (f"{SUP}/registry.py", "app/providers", "the registry is pure"),
    (f"{SUP}/scheduler.py", "app/providers", "scheduling is pure"),
    (f"{SUP}/monitor.py", "app/providers", "monitoring is pure"),
]
FORBIDDEN_AFTER: list[tuple[str, str, str]] = []
AS_IS_PACKAGES = [
    "app/agents/base",
    "app/agents/supervisor",
    "app/agents",
    "app/orchestration",
    "app/runtime",
    "app/tools",
    "app/planning",
    "app/capabilities",
    "app/providers/llm",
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
