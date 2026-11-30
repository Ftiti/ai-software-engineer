"""TaskGraph: links, cycles, ancestors, transitive reduction."""

import pytest

from app.planning import TaskGraph
from app.planning.exceptions import DependencyError


def test_links_keep_order_and_reasons() -> None:
    graph = TaskGraph(["a", "b", "c"])
    graph.link("c", "b", "declared")
    graph.link("c", "a", "after-analysis")
    graph.link("c", "b", "ignored second reason")
    assert graph.dependencies("c") == ["a", "b"]
    assert graph.reason("c", "b") == "declared"
    assert graph.dependents("a") == ["c"]
    assert graph.edges() == [("c", "a", "after-analysis"), ("c", "b", "declared")]


@pytest.mark.parametrize(
    ("action", "message"),
    [
        (lambda g: g.add("a"), "appears twice"),
        (lambda g: g.link("a", "zz", "x"), "Unknown task 'zz'"),
        (lambda g: g.link("a", "a", "x"), "cannot depend on itself"),
    ],
)
def test_invalid_construction(action, message: str) -> None:  # type: ignore[no-untyped-def]
    graph = TaskGraph(["a", "b"])
    with pytest.raises(DependencyError, match=message):
        action(graph)


def test_cycle_detection() -> None:
    graph = TaskGraph(["a", "b", "c"])
    graph.link("b", "a", "x")
    graph.link("c", "b", "x")
    assert graph.cycle() is None
    graph.link("a", "c", "x")
    assert graph.cycle() == ["a", "c", "b", "a"]


def test_transitive_reduction_and_ancestors() -> None:
    graph = TaskGraph(["a", "b", "c"])
    graph.link("b", "a", "x")
    graph.link("c", "b", "x")
    graph.link("c", "a", "redundant")
    graph.reduce()
    assert graph.dependencies("c") == ["b"]
    assert graph.ancestors("c") == {"a", "b"}
