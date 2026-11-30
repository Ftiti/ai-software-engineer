"""Dependency resolution: declared and implied edges, unknown references, cycles (FR-011)."""

import pytest

from app.planning import DependencyResolver, TaskDraft, TaskKind
from app.planning.exceptions import DependencyError


def draft(key: str, kind: TaskKind, *depends_on: str) -> TaskDraft:
    return TaskDraft(key=key, title=key, kind=kind, depends_on=list(depends_on))


def test_implied_dependencies_follow_the_kind_of_work() -> None:
    graph = DependencyResolver().resolve(
        [
            draft("analyze", TaskKind.ANALYZE),
            draft("inspect-a", TaskKind.INSPECT),
            draft("inspect-b", TaskKind.INSPECT),
            draft("design", TaskKind.DESIGN),
            draft("implement", TaskKind.IMPLEMENT),
            draft("tests", TaskKind.TEST),
            draft("run", TaskKind.VERIFY),
            draft("docs", TaskKind.DOCUMENT),
            draft("review", TaskKind.REVIEW),
            draft("report", TaskKind.REPORT),
        ]
    )
    assert {n: graph.dependencies(n) for n in graph.nodes} == {
        "analyze": [],
        "inspect-a": ["analyze"],
        "inspect-b": ["analyze"],
        "design": ["inspect-a", "inspect-b"],  # analyze is implied through the inspections
        "implement": ["design"],
        "tests": ["implement"],
        "run": ["tests"],
        "docs": ["implement"],
        "review": ["run", "docs"],
        "report": ["review"],
    }
    assert graph.reason("tests", "implement") == "after-change"
    assert graph.reason("review", "docs") == "wrap-up"


def test_declared_dependencies_are_kept() -> None:
    graph = DependencyResolver().resolve(
        [draft("analyze", TaskKind.ANALYZE), draft("reproduce", TaskKind.VERIFY, "analyze")]
    )
    assert (
        graph.dependencies("reproduce") == ["analyze"] and graph.reason("reproduce", "analyze") == "declared"
    )


def test_unknown_dependency_is_an_error() -> None:
    with pytest.raises(DependencyError, match="'b' depends on unknown task 'ghost'"):
        DependencyResolver().resolve([draft("a", TaskKind.ANALYZE), draft("b", TaskKind.DESIGN, "ghost")])


def test_cycles_are_detected_and_named() -> None:
    with pytest.raises(DependencyError, match=r"Dependency cycle: .*a.*b.*a"):
        DependencyResolver().resolve([draft("a", TaskKind.DESIGN, "b"), draft("b", TaskKind.DESIGN, "a")])


def test_duplicate_keys_are_an_error() -> None:
    with pytest.raises(DependencyError, match="appears twice"):
        DependencyResolver().resolve([draft("a", TaskKind.ANALYZE), draft("a", TaskKind.DESIGN)])
