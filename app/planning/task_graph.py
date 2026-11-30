"""A directed acyclic graph of tasks: ``task -> tasks it depends on``.

Nodes keep their insertion order (the strategy's order), which makes every traversal, and so every
plan, deterministic. Each edge remembers *why* it exists (explainability).
"""

from collections.abc import Iterable

from app.planning.exceptions import DependencyError


class TaskGraph:
    def __init__(self, nodes: Iterable[str] = ()) -> None:
        self._nodes: dict[str, int] = {}
        self._dependencies: dict[str, dict[str, str]] = {}
        for node in nodes:
            self.add(node)

    # -- Construction ----------------------------------------------------------------------------

    def add(self, node: str) -> None:
        if node in self._nodes:
            raise DependencyError(f"Task {node!r} appears twice in the plan")
        self._nodes[node] = len(self._nodes)
        self._dependencies[node] = {}

    def link(self, node: str, dependency: str, reason: str) -> None:
        """``node`` depends on ``dependency``. The first reason given for an edge is kept."""
        for name in (node, dependency):
            if name not in self._nodes:
                raise DependencyError(f"Unknown task {name!r} in a dependency of {node!r}")
        if node == dependency:
            raise DependencyError(f"Task {node!r} cannot depend on itself")
        self._dependencies[node].setdefault(dependency, reason)

    # -- Queries ---------------------------------------------------------------------------------

    @property
    def nodes(self) -> list[str]:
        return list(self._nodes)

    def position(self, node: str) -> int:
        return self._nodes[node]

    def dependencies(self, node: str) -> list[str]:
        return sorted(self._dependencies[node], key=self.position)

    def dependents(self, node: str) -> list[str]:
        return [n for n in self._nodes if node in self._dependencies[n]]

    def reason(self, node: str, dependency: str) -> str:
        return self._dependencies[node][dependency]

    def edges(self) -> list[tuple[str, str, str]]:
        """``(node, dependency, reason)`` in a deterministic order."""
        return [(n, d, self._dependencies[n][d]) for n in self._nodes for d in self.dependencies(n)]

    def ancestors(self, node: str) -> set[str]:
        """Every task ``node`` depends on, directly or not."""
        seen: set[str] = set()
        pending = list(self._dependencies[node])
        while pending:
            current = pending.pop()
            if current not in seen:
                seen.add(current)
                pending.extend(self._dependencies[current])
        return seen

    def cycle(self) -> list[str] | None:
        """A dependency cycle (``[a, b, a]``), or None when the graph is acyclic."""
        state: dict[str, int] = {}  # 1 = on the current path, 2 = done
        path: list[str] = []

        def visit(node: str) -> list[str] | None:
            state[node] = 1
            path.append(node)
            for dependency in self.dependencies(node):
                if state.get(dependency) == 1:
                    return [*path[path.index(dependency) :], dependency]
                if dependency not in state and (found := visit(dependency)):
                    return found
            path.pop()
            state[node] = 2
            return None

        for node in self._nodes:
            if node not in state and (found := visit(node)):
                return found
        return None

    def reduce(self) -> None:
        """Remove edges implied by others (transitive reduction): ``c -> a`` goes when ``c -> b -> a``."""
        for node in self._nodes:
            direct = list(self._dependencies[node])
            for dependency in direct:
                others = [d for d in direct if d != dependency and d in self._dependencies[node]]
                if any(dependency in self.ancestors(other) for other in others):
                    del self._dependencies[node][dependency]
