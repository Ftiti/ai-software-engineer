"""Validate the Knowledge Engine design against the Graphify knowledge graph of the code base.

Graphify extracts every import, call and inheritance edge from the real source (AST). This script reads
``graphify-out/graph.json`` and:

1. prints the module dependency diagram (Mermaid) of the components the design plugs into (``--as-is``);
2. checks the design's assumptions:
   - EXISTING: dependencies the design relies on must exist now;
   - FORBIDDEN: dependency paths that must never exist;
   - PLANNED / FORBIDDEN_DIRECT: what the implementation must (not) create (``--phase implemented``).

Usage (from the repository root, after ``graphify update .``):
    PY=$(cat graphify-out/.graphify_python)
    SCRIPT=specs/004-knowledge-engine/graphify/validate_design.py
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
KNOWLEDGE = "app/knowledge"
CAPABILITY = "app/capabilities/knowledge"
EMBEDDINGS = "app/providers/embeddings"
VECTORSTORE = "app/providers/vectorstore"

# (from, to, why): "from" depends on "to" (file or package prefix).
EXISTING = [
    (
        "app/capabilities/project/service.py",
        "app/capabilities/project/analyzer.py",
        "scanner reached via service",
    ),
    ("app/capabilities/project/scanner.py", "app/capabilities/filesystem", "discovery uses workspace rules"),
    (
        "app/capabilities/code_intelligence/service.py",
        "app/capabilities/code_intelligence/analyzer.py",
        "code structure source",
    ),
    ("app/providers/llm", "app/config", "provider pattern: configured by settings"),
    ("app/capabilities/base.py", "app/tools", "AsyncCapabilityTool extends BaseTool"),
    ("app/container.py", "app/capabilities/project", "project service built by the composition root"),
    (
        "app/container.py",
        "app/capabilities/code_intelligence",
        "code intelligence built by the composition root",
    ),
    ("app/capabilities/planning/capability.py", "app/planning", "planner assembled by its capability"),
]
PLANNED = [
    (f"{KNOWLEDGE}/engine.py", f"{KNOWLEDGE}/indexer.py", "engine indexes"),
    (f"{KNOWLEDGE}/engine.py", f"{KNOWLEDGE}/retriever.py", "engine retrieves"),
    (f"{KNOWLEDGE}/indexer.py", f"{KNOWLEDGE}/chunker.py", "documents are chunked"),
    (f"{KNOWLEDGE}/indexer.py", f"{KNOWLEDGE}/loaders", "files become documents"),
    (f"{KNOWLEDGE}/indexer.py", f"{KNOWLEDGE}/embeddings.py", "chunks are embedded"),
    (f"{KNOWLEDGE}/indexer.py", f"{KNOWLEDGE}/sources.py", "project read through a port"),
    (f"{KNOWLEDGE}/indexer.py", VECTORSTORE, "chunks stored through the abstraction"),
    (f"{KNOWLEDGE}/retriever.py", f"{KNOWLEDGE}/ranking.py", "results ranked"),
    (f"{KNOWLEDGE}/retriever.py", VECTORSTORE, "search through the abstraction"),
    (f"{KNOWLEDGE}/embeddings.py", EMBEDDINGS, "embedding abstraction"),
    (f"{CAPABILITY}/source.py", "app/capabilities/project", "file discovery reused"),
    (f"{CAPABILITY}/source.py", "app/capabilities/filesystem", "reading reused"),
    (f"{CAPABILITY}/source.py", "app/capabilities/code_intelligence", "code structure reused"),
    (f"{CAPABILITY}/tool.py", "app/capabilities/base.py", "tools extend AsyncCapabilityTool"),
    (f"{CAPABILITY}/tool.py", KNOWLEDGE, "tools call the engine"),
    ("app/container.py", CAPABILITY, "composition root registers the knowledge capability"),
]
# (from, to, why): no dependency path (direct or transitive) may exist.
FORBIDDEN = [
    ("app/agents", "app/capabilities", "agents act only through the Tool Manager"),
    ("app/tools", "app/capabilities", "tool system does not know capabilities"),
    ("app/providers", "app/capabilities", "providers depend on nothing above them"),
    ("app/providers", KNOWLEDGE, "providers depend on nothing above them"),
    (KNOWLEDGE, "app/tools", "the engine is not a tool"),
    (KNOWLEDGE, "app/capabilities", "the engine reads the project through ports"),
    (KNOWLEDGE, "app/orchestration", "reusable outside the graph"),
    (KNOWLEDGE, "app/agents", "agents use the engine, not the reverse"),
    (KNOWLEDGE, "app/providers/filesystem", "files only through the source port"),
    (KNOWLEDGE, "app/providers/terminal", "the engine runs no command"),
    (KNOWLEDGE, "app/providers/git", "the engine runs no git"),
    (KNOWLEDGE, "app/planning", "independent layers"),
    ("app/planning", KNOWLEDGE, "the planner knows the knowledge capability by name only"),
    ("app/tools", KNOWLEDGE, "tool system does not know the engine"),
]
FORBIDDEN_DIRECT = [
    (f"{KNOWLEDGE}/chunker.py", "app/providers", "chunking is pure"),
    # Corrected after the implementation run: ranking uses the store's result *type* (VectorHit, part
    # of the abstraction the core depends on); what must never happen is an embedding call or I/O.
    (f"{KNOWLEDGE}/ranking.py", EMBEDDINGS, "ranking computes no embedding"),
    (f"{KNOWLEDGE}/ranking.py", f"{VECTORSTORE}/chroma.py", "ranking uses the abstraction only"),
    (f"{KNOWLEDGE}/ranking.py", f"{VECTORSTORE}/qdrant.py", "ranking uses the abstraction only"),
    (KNOWLEDGE, f"{VECTORSTORE}/chroma.py", "the engine never knows a concrete store"),
    (KNOWLEDGE, f"{VECTORSTORE}/qdrant.py", "the engine never knows a concrete store"),
    (KNOWLEDGE, f"{EMBEDDINGS}/ollama.py", "the engine never knows a concrete embedding provider"),
    (f"{KNOWLEDGE}/metadata.py", "app/providers/embeddings", "classification is pure"),
    (f"{KNOWLEDGE}/loaders", "app/providers", "loaders parse text, they do not read files"),
    (f"{CAPABILITY}/tool.py", "app/capabilities/project", "tools talk to the engine only"),
    (EMBEDDINGS, VECTORSTORE, "provider families stay independent"),
    (VECTORSTORE, EMBEDDINGS, "provider families stay independent"),
]
AS_IS_PACKAGES = [
    "app/agents",
    "app/orchestration",
    "app/tools",
    "app/capabilities/base.py",
    "app/capabilities/filesystem",
    "app/capabilities/code_intelligence",
    "app/capabilities/project",
    "app/capabilities/planning",
    CAPABILITY,
    "app/planning",
    KNOWLEDGE,
    "app/providers/llm",
    EMBEDDINGS,
    VECTORSTORE,
    "app/providers/filesystem",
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
