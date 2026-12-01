"""Validate the Memory Engine design against the Graphify knowledge graph of the code base.

Graphify extracts every import, call and inheritance edge from the real source (AST). This script reads
``graphify-out/graph.json`` and:

1. prints the module dependency diagram (Mermaid) of the components the design plugs into (``--as-is``);
2. checks the design's assumptions:
   - EXISTING: dependencies the design relies on must exist now;
   - FORBIDDEN: dependency paths that must never exist;
   - PLANNED / FORBIDDEN_DIRECT: what the implementation must (not) create (``--phase implemented``).

Usage (from the repository root, after ``graphify update .``):
    PY=$(cat graphify-out/.graphify_python)
    SCRIPT=specs/005-memory-engine/graphify/validate_design.py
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
MEMORY = "app/memory"
CAPABILITY = "app/capabilities/memory"
STORAGE = "app/providers/memorystore"
EMBEDDINGS = "app/providers/embeddings"
VECTORSTORE = "app/providers/vectorstore"

# (from, to, why): "from" depends on "to" (file or package prefix).
EXISTING = [
    ("app/knowledge/embeddings.py", EMBEDDINGS, "embedding service to move down and share"),
    ("app/knowledge/indexer.py", VECTORSTORE, "vector store abstraction to reuse"),
    (
        "app/capabilities/knowledge/source.py",
        "app/capabilities/project",
        "project identity to extract and share",
    ),
    ("app/providers/llm", "app/config", "LLM provider for summaries"),
    ("app/capabilities/base.py", "app/tools", "AsyncCapabilityTool extends BaseTool"),
    ("app/container.py", "app/providers/llm", "composition root builds the LLM provider"),
    ("app/container.py", "app/capabilities/knowledge", "composition root builds knowledge"),
]
PLANNED = [
    (f"{MEMORY}/engine.py", f"{MEMORY}/manager.py", "facade over the manager"),
    (f"{MEMORY}/engine.py", f"{MEMORY}/retriever.py", "recall"),
    (f"{MEMORY}/engine.py", f"{MEMORY}/compression.py", "conversation compression"),
    (f"{MEMORY}/manager.py", f"{MEMORY}/stores", "one store per memory type"),
    (f"{MEMORY}/stores", STORAGE, "persistence through the repository contract"),
    (f"{MEMORY}/stores", f"{MEMORY}/privacy.py", "redaction before storage"),
    (f"{MEMORY}/embeddings.py", EMBEDDINGS, "shared embedding service"),
    (f"{MEMORY}/embeddings.py", VECTORSTORE, "vectors in the shared store abstraction"),
    (f"{MEMORY}/compression.py", f"{MEMORY}/summarizer.py", "summaries"),
    (f"{MEMORY}/summarizer.py", "app/providers/llm", "LLM summaries"),
    ("app/knowledge/embeddings.py", EMBEDDINGS, "knowledge extends the moved service"),
    (f"{CAPABILITY}/tool.py", MEMORY, "tools call the engine"),
    (f"{CAPABILITY}/scope.py", "app/capabilities/project", "project identity"),
    (
        "app/capabilities/knowledge/source.py",
        "app/capabilities/project/identity.py",
        "shared project identity",
    ),
    ("app/container.py", CAPABILITY, "composition root registers the memory capability"),
]
# (from, to, why): no dependency path (direct or transitive) may exist.
FORBIDDEN = [
    ("app/tools", "app/capabilities", "tool system does not know capabilities"),
    ("app/providers", "app/capabilities", "providers depend on nothing above them"),
    ("app/providers", MEMORY, "providers depend on nothing above them"),
    (MEMORY, "app/tools", "the engine is not a tool"),
    (MEMORY, "app/capabilities", "the engine knows scopes, not capabilities"),
    (MEMORY, "app/orchestration", "reusable by the graph, not dependent on it"),
    (MEMORY, "app/agents", "agents use memory, not the reverse"),
    (MEMORY, "app/knowledge", "independent engines: shared parts live in providers"),
    (MEMORY, "app/planning", "independent engines"),
    (MEMORY, "app/providers/filesystem", "no project file access"),
    (MEMORY, "app/providers/terminal", "no command"),
    ("app/knowledge", MEMORY, "independent engines"),
    ("app/planning", MEMORY, "independent engines"),
]
FORBIDDEN_DIRECT = [
    (MEMORY, f"{STORAGE}/sqlite.py", "the engine never knows the concrete database"),
    (MEMORY, f"{VECTORSTORE}/chroma.py", "the engine never knows a concrete vector store"),
    (f"{MEMORY}/privacy.py", "app/providers", "redaction is pure"),
    (f"{MEMORY}/compression.py", STORAGE, "compression works through the stores"),
    (f"{CAPABILITY}/tool.py", "app/capabilities/project", "tools talk to the engine only"),
    (STORAGE, EMBEDDINGS, "provider families stay independent"),
    (STORAGE, VECTORSTORE, "provider families stay independent"),
]
AS_IS_PACKAGES = [
    "app/agents",
    "app/orchestration",
    "app/tools",
    "app/capabilities/base.py",
    "app/capabilities/project",
    "app/capabilities/knowledge",
    "app/knowledge",
    "app/planning",
    MEMORY,
    "app/providers/llm",
    EMBEDDINGS,
    VECTORSTORE,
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
