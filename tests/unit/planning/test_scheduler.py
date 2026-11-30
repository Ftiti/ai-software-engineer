"""Scheduling: deterministic order, parallel stages, critical path (FR-012)."""

import pytest

from app.planning import Scheduler, TaskGraph
from app.planning.exceptions import DependencyError


@pytest.fixture
def diamond() -> TaskGraph:
    graph = TaskGraph(["analyze", "inspect-b", "inspect-a", "design", "report"])
    graph.link("inspect-b", "analyze", "x")
    graph.link("inspect-a", "analyze", "x")
    graph.link("design", "inspect-a", "x")
    graph.link("design", "inspect-b", "x")
    graph.link("report", "design", "x")
    return graph


def test_order_respects_dependencies_and_strategy_order(diamond: TaskGraph) -> None:
    assert Scheduler().order(diamond) == ["analyze", "inspect-b", "inspect-a", "design", "report"]


def test_stages_group_parallel_tasks(diamond: TaskGraph) -> None:
    assert Scheduler().stages(diamond) == [["analyze"], ["inspect-b", "inspect-a"], ["design"], ["report"]]


def test_critical_path_follows_the_longest_chain(diamond: TaskGraph) -> None:
    durations = {"analyze": 10, "inspect-b": 5, "inspect-a": 30, "design": 20, "report": 5}
    assert Scheduler().critical_path(diamond, durations) == ["analyze", "inspect-a", "design", "report"]


def test_independent_tasks_keep_their_order() -> None:
    graph = TaskGraph(["c", "a", "b"])
    assert Scheduler().order(graph) == ["c", "a", "b"]
    assert Scheduler().stages(graph) == [["c", "a", "b"]]


def test_a_cycle_cannot_be_scheduled() -> None:
    graph = TaskGraph(["a", "b"])
    graph.link("a", "b", "x")
    graph.link("b", "a", "x")
    with pytest.raises(DependencyError, match="cycle"):
        Scheduler().order(graph)
