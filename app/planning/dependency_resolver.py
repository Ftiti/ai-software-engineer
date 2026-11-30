"""Dependency resolution: from task drafts to a validated task graph.

Two sources of edges, each recorded with its reason:

* **declared** by the strategy (``depends_on`` keys);
* **implied** by the kinds of work, in the strategy's order:

  ============  =====================================================================
  rule          a task of kind ...  depends on ...
  ============  =====================================================================
  after-analysis   inspect             the last analyze before it
  after-inspection design              every analyze/inspect before it (since the last design)
  after-preparation implement, fix,    the last design before it, else the last analyze/inspect
                   migrate, configure
  after-change     test, document      the last code change before it, else as after-preparation
  after-change     verify              the last code change or test before it
  wrap-up          review, report      every task before it that nothing depends on yet
  ============  =====================================================================

Unknown references and cycles are errors (:class:`DependencyError`, naming the cycle); redundant
edges are removed (transitive reduction) so each remaining edge is meaningful.
"""

from collections.abc import Sequence

from app.planning.exceptions import DependencyError
from app.planning.task import CODE_CHANGE_KINDS, TaskDraft, TaskKind
from app.planning.task_graph import TaskGraph

_PREPARATION = frozenset({TaskKind.ANALYZE, TaskKind.INSPECT})
_PREPARED = frozenset({TaskKind.IMPLEMENT, TaskKind.FIX, TaskKind.MIGRATE, TaskKind.CONFIGURE})
_FOLLOW_CHANGES = frozenset({TaskKind.TEST, TaskKind.DOCUMENT})
_WRAP_UP = frozenset({TaskKind.REVIEW, TaskKind.REPORT})


class DependencyResolver:
    def resolve(self, drafts: Sequence[TaskDraft]) -> TaskGraph:
        graph = TaskGraph(d.key for d in drafts)
        for draft in drafts:
            for dependency in draft.depends_on:
                if dependency not in {d.key for d in drafts}:
                    raise DependencyError(f"Task {draft.key!r} depends on unknown task {dependency!r}")
                graph.link(draft.key, dependency, "declared")
        for index, draft in enumerate(drafts):
            for dependency, reason in self._implied(draft, drafts[:index], graph):
                graph.link(draft.key, dependency, reason)
        cycle = graph.cycle()
        if cycle:
            raise DependencyError(f"Dependency cycle: {' -> '.join(cycle)}")
        graph.reduce()
        return graph

    def _implied(
        self, draft: TaskDraft, before: Sequence[TaskDraft], graph: TaskGraph
    ) -> list[tuple[str, str]]:
        def last(kinds: frozenset[TaskKind]) -> TaskDraft | None:
            return next((d for d in reversed(before) if d.kind in kinds), None)

        if draft.kind is TaskKind.INSPECT:
            found = last(frozenset({TaskKind.ANALYZE}))
            return [(found.key, "after-analysis")] if found else []
        if draft.kind is TaskKind.DESIGN:
            since = _after_last(before, TaskKind.DESIGN)
            return [(d.key, "after-inspection") for d in since if d.kind in _PREPARATION]
        if draft.kind in _FOLLOW_CHANGES and (change := last(CODE_CHANGE_KINDS)) is not None:
            return [(change.key, "after-change")]
        if draft.kind in _PREPARED | _FOLLOW_CHANGES:
            found = last(frozenset({TaskKind.DESIGN})) or last(_PREPARATION)
            return [(found.key, "after-preparation")] if found else []
        if draft.kind is TaskKind.VERIFY:
            found = last(CODE_CHANGE_KINDS | {TaskKind.TEST})
            return [(found.key, "after-change")] if found else []
        if draft.kind in _WRAP_UP:
            loose = [d for d in before if not any(d.key in graph.dependencies(o.key) for o in before)]
            return [(d.key, "wrap-up") for d in loose]
        return []


def _after_last(drafts: Sequence[TaskDraft], kind: TaskKind) -> list[TaskDraft]:
    """Drafts after the last one of ``kind`` (all of them when there is none)."""
    for index in range(len(drafts) - 1, -1, -1):
        if drafts[index].kind is kind:
            return list(drafts[index + 1 :])
    return list(drafts)
