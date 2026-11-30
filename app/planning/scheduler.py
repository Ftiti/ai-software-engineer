"""Scheduling: in which order tasks run, which can run together, and which chain sets the duration.

* :meth:`Scheduler.order`: topological order (Kahn); among ready tasks the strategy's order wins, so
  the result is deterministic and reads like the strategy.
* :meth:`Scheduler.stages`: tasks grouped by depth; a stage only depends on earlier stages, so its
  tasks could run in parallel.
* :meth:`Scheduler.critical_path`: the longest chain by estimated duration (what to watch).
"""

from collections.abc import Mapping

from app.planning.exceptions import DependencyError
from app.planning.task_graph import TaskGraph


class Scheduler:
    def order(self, graph: TaskGraph) -> list[str]:
        remaining = {node: set(graph.dependencies(node)) for node in graph.nodes}
        ordered: list[str] = []
        while remaining:
            ready = [node for node, deps in remaining.items() if not deps]
            if not ready:
                raise DependencyError(f"Dependency cycle among {', '.join(sorted(remaining))}")
            node = min(ready, key=graph.position)
            ordered.append(node)
            del remaining[node]
            for deps in remaining.values():
                deps.discard(node)
        return ordered

    def stages(self, graph: TaskGraph) -> list[list[str]]:
        depth: dict[str, int] = {}
        for node in self.order(graph):
            depth[node] = 1 + max((depth[d] for d in graph.dependencies(node)), default=-1)
        groups: dict[int, list[str]] = {}
        for node in self.order(graph):
            groups.setdefault(depth[node], []).append(node)
        return [groups[index] for index in sorted(groups)]

    def critical_path(self, graph: TaskGraph, durations: Mapping[str, int]) -> list[str]:
        """Longest chain by duration; ties are broken by the strategy's order."""
        total: dict[str, int] = {}
        previous: dict[str, str | None] = {}
        for node in self.order(graph):
            best = max(graph.dependencies(node), key=lambda d: (total[d], -graph.position(d)), default=None)
            total[node] = durations.get(node, 0) + (total[best] if best else 0)
            previous[node] = best
        if not total:
            return []
        end: str | None = max(total, key=lambda n: (total[n], -graph.position(n)))
        path: list[str] = []
        while end is not None:
            path.append(end)
            end = previous[end]
        return path[::-1]
