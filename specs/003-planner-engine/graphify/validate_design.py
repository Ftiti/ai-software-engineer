"""Validate the Planner Engine design against the Graphify knowledge graph of the code base.

Graphify extracts every import, call and inheritance edge from the real source (AST). This script
reads ``graphify-out/graph.json`` and:

1. prints the module dependency diagram (Mermaid) of the components the design plugs into
   (``--as-is``);
2. checks the design's assumptions:
   - EXISTING: dependencies the design relies on must exist now;
   - FORBIDDEN: dependency paths that must never exist (the planner never executes: no path to the
     tool system, capabilities, orchestration or OS providers);
   - PLANNED / FORBIDDEN_DIRECT: what the implementation must (not) create (``--phase implemented``).

Usage (from the repository root, after ``graphify update .``):
    PY=$(cat graphify-out/.graphify_python)
    SCRIPT=specs/003-planner-engine/graphify/validate_design.py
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
PLANNING = "app/planning"
CAPABILITY = "app/capabilities/planning"

# (from, to, why): "from" depends on "to" (file or package prefix).
EXISTING = [
    ("app/agents/base/agent.py", "app/providers/llm", "LLMProvider abstraction to reuse"),
    ("app/providers/llm", "app/config", "providers configured by settings"),
    ("app/capabilities/project/service.py", "app/capabilities/project/analyzer.py", "Project Model source"),
    ("app/capabilities/base.py", "app/tools", "AsyncCapabilityTool extends BaseTool"),
    ("app/container.py", "app/capabilities/project", "project service built by the composition root"),
    ("app/container.py", "app/providers/llm", "LLM provider built by the composition root"),
    ("app/tools/manager.py", "app/tools/registry.py", "ToolManager looks tools up in the registry"),
]
PLANNED = [
    (f"{PLANNING}/planner.py", f"{PLANNING}/interpreter.py", "understand the request"),
    (f"{PLANNING}/planner.py", f"{PLANNING}/strategy", "draft tasks with a strategy"),
    (f"{PLANNING}/planner.py", f"{PLANNING}/dependency_resolver.py", "resolve dependencies"),
    (f"{PLANNING}/planner.py", f"{PLANNING}/scheduler.py", "order tasks"),
    (f"{PLANNING}/planner.py", f"{PLANNING}/estimator.py", "estimate"),
    (f"{PLANNING}/planner.py", f"{PLANNING}/validator.py", "validate"),
    (f"{PLANNING}/planner.py", f"{PLANNING}/context.py", "read-only context port"),
    (f"{PLANNING}/dependency_resolver.py", f"{PLANNING}/task_graph.py", "DAG"),
    (f"{PLANNING}/scheduler.py", f"{PLANNING}/task_graph.py", "DAG"),
    (f"{PLANNING}/interpreter.py", "app/providers/llm", "LLM understands the request"),
    (f"{CAPABILITY}/tool.py", "app/capabilities/base.py", "tools extend AsyncCapabilityTool"),
    (f"{CAPABILITY}/tool.py", PLANNING, "tools call the planner"),
    (f"{CAPABILITY}/context.py", "app/capabilities/project", "Project Model adapter"),
    ("app/container.py", CAPABILITY, "composition root registers the planning capability"),
]
# (from, to, why): no dependency path (direct or transitive) may exist.
FORBIDDEN = [
    ("app/agents", "app/capabilities", "agents act only through the Tool Manager"),
    ("app/tools", "app/capabilities", "tool system does not know capabilities"),
    ("app/providers", "app/capabilities", "providers depend on nothing above them"),
    (PLANNING, "app/tools", "the planner never calls tools (FR-019)"),
    (PLANNING, "app/capabilities", "the planner knows capabilities by name only (NFR-003)"),
    (PLANNING, "app/orchestration", "planning is reusable outside the graph"),
    (PLANNING, "app/agents", "planning does not depend on agents"),
    (PLANNING, "app/providers/terminal", "the planner never runs commands"),
    (PLANNING, "app/providers/filesystem", "the planner never touches files"),
    (PLANNING, "app/providers/git", "the planner never runs git"),
    ("app/tools", PLANNING, "tool system does not know the planner"),
    ("app/providers", PLANNING, "providers depend on nothing above them"),
]
FORBIDDEN_DIRECT = [
    (f"{PLANNING}/strategy", "app/providers", "strategies are pure: no LLM, no OS"),
    (f"{PLANNING}/scheduler.py", "app/providers", "scheduling is pure"),
    (f"{PLANNING}/dependency_resolver.py", "app/providers", "resolution is pure"),
    (f"{PLANNING}/validator.py", "app/providers", "validation is pure"),
    (f"{PLANNING}/estimator.py", "app/providers", "estimation is pure"),
    (f"{CAPABILITY}/tool.py", "app/capabilities/project", "tools talk to the planner only"),
]
AS_IS_PACKAGES = [
    "app/agents",
    "app/orchestration",
    "app/tools",
    "app/capabilities/base.py",
    "app/capabilities/project",
    "app/capabilities/filesystem",
    "app/capabilities/code_intelligence",
    "app/capabilities/git",
    "app/capabilities/terminal",
    CAPABILITY,
    PLANNING,
    "app/providers/llm",
    "app/providers/filesystem",
    "app/providers/terminal",
    "app/providers/git",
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
