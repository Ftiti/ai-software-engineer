"""Validate the Architect Agent design against the Graphify knowledge graph of the code base.

Graphify extracts every import, call and inheritance edge from the real source (AST). This script reads
``graphify-out/graph.json`` and:

1. prints the module dependency diagram (Mermaid) of the components the design plugs into (``--as-is``);
2. checks the design's assumptions:
   - EXISTING: dependencies the design relies on must exist now;
   - FORBIDDEN: dependency paths that must never exist;
   - PLANNED / FORBIDDEN_DIRECT: what the implementation must (not) create (``--phase implemented``).

Usage (from the repository root, after ``graphify update .``):
    PY=$(cat graphify-out/.graphify_python)
    SCRIPT=specs/009-architect-agent/graphify/validate_design.py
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
ARCH = "app/agents/architect"
DOCS_CAP = "app/capabilities/documents"
DOCS_PROVIDER = "app/providers/documents"
CODE = "app/capabilities/code_intelligence"
EXCLUDED_SOURCES: tuple[str, ...] = ()

# (from, to, why): "from" depends on "to" (file or package prefix).
EXISTING = [
    (f"{CODE}/service.py", f"{CODE}/indexer.py", "the index the dependency_graph tool will read"),
    (f"{CODE}/tool.py", f"{CODE}/service.py", "Code Intelligence tools wrap the service"),
    ("app/agents/base/specialist.py", "app/runtime/handlers/tool_loop.py", "the agent contract (Sprint 14)"),
    ("app/agents/supervisor/agent.py", "app/agents/supervisor/scheduler.py", "plan review (preassign)"),
    ("app/capabilities/memory/tool.py", "app/memory", "the remember / recall tools"),
    (
        "app/memory/stores/base.py",
        "app/memory/privacy.py",
        "the Redactor the documents capability will reuse",
    ),
    ("app/container.py", "app/agents/base/discovery.py", "agents are discovered"),
]
EXISTING_BEFORE: list[tuple[str, str, str]] = []
PLANNED = [
    (f"{ARCH}/agent.py", f"{ARCH}/analyzer.py", "facts first"),
    (f"{ARCH}/agent.py", f"{ARCH}/dependency_analyzer.py", "dependency analysis"),
    (f"{ARCH}/agent.py", f"{ARCH}/smell_detector.py", "smells and patterns"),
    (f"{ARCH}/agent.py", f"{ARCH}/estimator.py", "complexity"),
    (f"{ARCH}/agent.py", f"{ARCH}/strategist.py", "strategy"),
    (f"{ARCH}/agent.py", f"{ARCH}/designer.py", "the proposal"),
    (f"{ARCH}/agent.py", f"{ARCH}/reporter.py", "the report"),
    (f"{ARCH}/agent.py", "app/agents/base/specialist.py", "the Architect implements the agent contract"),
    (f"{ARCH}/analyzer.py", "app/runtime", "facts through the task's ToolInvoker"),
    (f"{ARCH}/designer.py", "app/providers/llm", "the LLM writes the proposal"),
    (f"{CODE}/tool.py", f"{CODE}/schemas.py", "the dependency_graph tool and its models"),
    (f"{DOCS_CAP}/tool.py", f"{DOCS_CAP}/service.py", "documents tools wrap their service"),
    (f"{DOCS_CAP}/service.py", DOCS_PROVIDER, "the file write stays in a provider"),
    (f"{DOCS_CAP}/service.py", "app/memory/privacy.py", "secrets redacted (Redactor reused)"),
    ("app/container.py", DOCS_CAP, "the composition root registers the documents capability"),
]
# (from, to, why): no dependency path (direct or transitive) may exist.
FORBIDDEN = [
    (ARCH, "app/capabilities", "facts come through tools, never from capabilities"),
    (ARCH, "app/planning", "the plan comes through the Runtime"),
    (ARCH, "app/knowledge", "knowledge through retrieve_context"),
    (ARCH, "app/memory", "memory through remember / recall"),
    (ARCH, "app/mcp", "MCP tools come through the Tool Manager"),
    (ARCH, "app/agents/supervisor", "agents do not know the Supervisor"),
    (ARCH, "app/providers/filesystem", "the Architect never touches files"),
    (ARCH, "app/providers/documents", "documents are saved through a tool"),
    (ARCH, "app/providers/terminal", "no command"),
    (ARCH, "app/providers/git", "no git"),
    ("app/agents/supervisor", ARCH, "the Supervisor is not coupled to the Architect"),
    ("app/runtime", "app/agents", "the Runtime knows no agent"),
    (DOCS_PROVIDER, "app/capabilities", "providers depend on nothing above them"),
    (DOCS_PROVIDER, "app/memory", "providers depend on nothing above them"),
]
FORBIDDEN_DIRECT = [
    (f"{ARCH}/dependency_analyzer.py", "app/providers", "dependency analysis is pure"),
    (f"{ARCH}/smell_detector.py", "app/providers", "smell detection is pure"),
    (f"{ARCH}/estimator.py", "app/providers", "estimation is pure"),
    (f"{ARCH}/strategist.py", "app/providers", "strategy is pure"),
    (f"{ARCH}/dependency_analyzer.py", "app/tools", "dependency analysis is pure"),
    (f"{ARCH}/smell_detector.py", "app/tools", "smell detection is pure"),
]
FORBIDDEN_AFTER: list[tuple[str, str, str]] = []
AS_IS_PACKAGES = [
    "app/agents/architect",
    "app/agents/base",
    "app/agents/supervisor",
    "app/runtime",
    "app/tools",
    "app/capabilities/code_intelligence",
    "app/capabilities/project",
    "app/capabilities/knowledge",
    "app/capabilities/memory",
    "app/memory",
    "app/providers/llm",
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
