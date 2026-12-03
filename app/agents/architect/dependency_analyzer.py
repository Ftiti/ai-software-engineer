"""Dependency analysis: components, edges, cycles, coupling metrics, public API and the impact of a task.

Pure functions of the module graph (no tool, no I/O). Modules are grouped into components by package:
the first ``depth`` segments (``app.runtime``), one more under a container segment (``app.capabilities.git``).
Cycles are strongly connected components (Tarjan) of the module and of the component graphs.
"""

import re
import sys
from collections import defaultdict
from collections.abc import Iterable, Mapping

from app.agents.architect.schemas import (
    ApiModule,
    ArchitectureFacts,
    ComponentEdge,
    ComponentMetrics,
    Cycle,
    DependencyAnalysis,
    GraphFacts,
    Impact,
    ModuleMetrics,
)
from app.runtime import WorkTask

CONTAINERS = frozenset(
    [
        "capabilities",
        "providers",
        "agents",
        "services",
        "modules",
        "apps",
        "packages",
        "plugins",
        "components",
        "features",
        "domains",
        "domain",
        "contrib",
        "extensions",
    ]
)
STOPWORDS = frozenset(
    [
        "with",
        "from",
        "into",
        "that",
        "this",
        "have",
        "when",
        "what",
        "where",
        "which",
        "should",
        "would",
        "could",
        "make",
        "add",
        "the",
        "and",
        "for",
        "design",
        "analyse",
        "analyze",
        "inspect",
        "project",
        "code",
        "module",
        "implement",
        "change",
        "file",
        "files",
        "task",
        "plan",
        "using",
        "about",
        "their",
        "them",
        "then",
        "than",
    ]
)
_PATH = re.compile(r"[\w./-]+\.[a-zA-Z0-9]{1,5}")
_DOTTED = re.compile(r"\b[a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*)+\b")
_WORD = re.compile(r"[a-zA-Z][a-zA-Z0-9_]{3,}")
MAX_IMPACT = 60


def component_of(module: str, depth: int = 2, nested: frozenset[str] = frozenset()) -> str:
    """The component of a module: its first ``depth`` segments, one more when that package is a container
    of sub-packages (``app.capabilities`` -> ``app.capabilities.git``)."""
    parts = module.split(".")
    if len(parts) > depth and ".".join(parts[:depth]) in nested:
        return ".".join(parts[: depth + 1])
    return ".".join(parts[: min(depth, len(parts))])


def nested_containers(modules: Iterable[str], depth: int = 2) -> frozenset[str]:
    """Container packages (by name) that hold sub-packages, e.g. ``app.capabilities`` with ``git/``."""
    found = set()
    for module in modules:
        parts = module.split(".")
        if len(parts) > depth + 1 and parts[depth - 1] in CONTAINERS:
            found.add(".".join(parts[:depth]))
    return frozenset(found)


def strongly_connected(nodes: Iterable[str], edges: Mapping[str, Iterable[str]]) -> list[list[str]]:
    """Tarjan's algorithm, iterative; only the components with at least two members."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    found: list[list[str]] = []
    counter = 0
    for root in sorted(nodes):
        if root in index:
            continue
        work: list[tuple[str, Iterable[str]]] = [(root, iter(sorted(edges.get(root, ()))))]
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        while work:
            node, children = work[-1]
            advanced = False
            for child in children:
                if child not in index:
                    index[child] = low[child] = counter
                    counter += 1
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(sorted(edges.get(child, ())))))
                    advanced = True
                    break
                if child in on_stack:
                    low[node] = min(low[node], index[child])
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                members: list[str] = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    members.append(member)
                    if member == node:
                        break
                if len(members) > 1:
                    found.append(sorted(members))
    return sorted(found)


class DependencyAnalyzer:
    def __init__(self, *, depth: int = 2, hub_fan: int = 10) -> None:
        self._depth = depth
        self._hub_fan = hub_fan

    def analyze(self, graph: GraphFacts | None) -> DependencyAnalysis:
        if graph is None or not graph.nodes:
            return DependencyAnalysis()
        modules = {node.module: node for node in graph.nodes}
        out_edges: dict[str, set[str]] = defaultdict(set)
        in_edges: dict[str, set[str]] = defaultdict(set)
        for edge in graph.edges:
            if edge.source in modules and edge.target in modules and edge.source != edge.target:
                out_edges[edge.source].add(edge.target)
                in_edges[edge.target].add(edge.source)
        nested = nested_containers(modules, self._depth)
        component = {name: component_of(name, self._depth, nested) for name in modules}
        comp_edges: dict[tuple[str, str], int] = defaultdict(int)
        for edge in graph.edges:
            a, b = component.get(edge.source), component.get(edge.target)
            if a and b and a != b:
                comp_edges[(a, b)] += edge.imports
        comp_out: dict[str, set[str]] = defaultdict(set)
        comp_in: dict[str, set[str]] = defaultdict(set)
        for a, b in comp_edges:
            comp_out[a].add(b)
            comp_in[b].add(a)
        components = sorted(set(component.values()))
        metrics = []
        for name in components:
            members = [m for m, c in component.items() if c == name]
            ca, ce = len(comp_in[name]), len(comp_out[name])
            metrics.append(
                ComponentMetrics(
                    name=name,
                    modules=len(members),
                    lines=sum(modules[m].lines for m in members),
                    fan_in=ca,
                    fan_out=ce,
                    instability=round(ce / (ca + ce), 2) if ca + ce else 0.0,
                )
            )
        module_metrics = [
            ModuleMetrics(
                module=name,
                path=node.path,
                component=component[name],
                lines=node.lines,
                symbols=node.classes + node.functions,
                fan_in=len(in_edges[name]),
                fan_out=len(out_edges[name]),
            )
            for name, node in sorted(modules.items())
        ]
        cycles = [Cycle(level="module", members=c) for c in strongly_connected(modules, out_edges)]
        seen = {frozenset(c.members) for c in cycles}  # a cycle of single-module components is listed once
        cycles += [
            Cycle(level="component", members=c)
            for c in strongly_connected(components, comp_out)
            if frozenset(c) not in seen
        ]
        hubs = [
            m.module
            for m in module_metrics
            if m.fan_in >= self._hub_fan and m.fan_out >= max(1, self._hub_fan // 2)
        ]
        used_by = {name: len({component[s] for s in in_edges[name]} - {component[name]}) for name in modules}
        public = sorted((n for n in modules if used_by[n] > 0), key=lambda n: (-used_by[n], n))[:10]
        local_roots = {name.split(".")[0] for name in modules}
        external = {
            name: count
            for name, count in graph.external.items()
            if name not in sys.stdlib_module_names and name not in local_roots and not name.startswith("_")
        }
        return DependencyAnalysis(
            components=metrics,
            component_edges=[
                ComponentEdge(source=a, target=b, imports=n) for (a, b), n in sorted(comp_edges.items())
            ],
            modules=module_metrics,
            cycles=cycles,
            hubs=hubs,
            public_api=[
                ApiModule(
                    module=n,
                    component=component[n],
                    used_by_components=used_by[n],
                    classes=modules[n].class_names[:8],
                )
                for n in public
            ],
            external=dict(sorted(external.items(), key=lambda kv: (-kv[1], kv[0]))),
            module_edges=sorted((a, b) for a, targets in out_edges.items() for b in targets),
        )

    def impact(
        self, analysis: DependencyAnalysis, facts: ArchitectureFacts, task: WorkTask, request: str = ""
    ) -> Impact | None:
        """The modules a task touches (seeds) and the modules that import them directly. Going further
        would reach the composition root and, through it, almost everything: noise, not impact."""
        if not analysis.modules:
            return None
        by_path = {m.path: m.module for m in analysis.modules}
        names = {m.module for m in analysis.modules}
        text = " ".join([task.title, task.description, " ".join(task.targets), request])
        seeds: dict[str, str] = {}

        def add(module: str, why: str) -> None:
            seeds.setdefault(module, why)

        paths = {t.strip("./") for t in [*task.targets, *_PATH.findall(text)] if "/" in t or "." in t}
        for token in sorted(paths):
            if "/" in token:  # a path: exact, or the end of a project path
                matches = [m for p, m in by_path.items() if p == token or p.endswith("/" + token)]
            else:  # a bare file name: only when it designates one file
                matches = [m for p, m in by_path.items() if p.rsplit("/", 1)[-1] == token]
                matches = matches if len(matches) == 1 else []
            for module in matches:
                add(module, f"named in the task: {token}")
        for token in sorted(set(_DOTTED.findall(text)) | {t for t in task.targets if "/" not in t}):
            for module in names:
                if module == token or module.startswith(token + "."):
                    add(module, f"named in the task: {token}")
        for passage in facts.knowledge:
            for part in re.split(r"[,\s]+", passage.citation):
                path = part.split(":")[0]
                if path in by_path:
                    add(by_path[path], f"found by knowledge search: {path}")
        if not seeds:  # no file or module named: fall back on words of the task
            counts: dict[str, int] = defaultdict(int)
            for module in names:
                for segment in set(module.lower().split(".")):
                    counts[segment] += 1
            common = {segment for segment, n in counts.items() if n > len(names) / 2}  # e.g. the root package
            words = (
                {w.lower() for w in _WORD.findall(f"{task.title} {task.description}")} - STOPWORDS - common
            )
            for module in names:
                segments = set(module.lower().split("."))
                for word in sorted(words & segments):
                    add(module, f"matches '{word}'")
        if not seeds:
            return None
        reverse: dict[str, set[str]] = defaultdict(set)
        for a, b in analysis.module_edges:
            reverse[b].add(a)
        impacted = dict.fromkeys(sorted(seeds))
        dependents: dict[str, list[str]] = {}
        frontier = list(impacted)
        for _depth in range(1):
            following: list[str] = []
            for module in frontier:
                users = sorted(reverse.get(module, ()))
                if users and module in seeds:
                    dependents[module] = users
                for user in users:
                    if user not in impacted and len(impacted) < MAX_IMPACT:
                        impacted[user] = None
                        following.append(user)
            frontier = following
        lines = {m.module: m.lines for m in analysis.modules}
        components = sorted({_comp(analysis, m) for m in impacted})
        return Impact(
            seeds=sorted(seeds),
            modules=list(impacted),
            components=components,
            dependents=dependents,
            lines=sum(lines.get(m, 0) for m in impacted),
            sources=[f"{m}: {why}" for m, why in sorted(seeds.items())],
        )


def _comp(analysis: DependencyAnalysis, module: str) -> str:
    return next((m.component for m in analysis.modules if m.module == module), module)
