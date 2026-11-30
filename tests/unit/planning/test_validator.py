"""Plan validation on hand-made plans (FR-017, US3)."""

import pytest

from app.planning import CapabilityCatalog, PlanValidator, RuleBasedInterpreter
from app.planning.schemas import NO_CONTEXT, Approval, ExecutionPlan, PlanStatus, Question
from app.planning.task import Task, TaskKind


def task(
    id: str,
    kind: TaskKind,
    *depends_on: str,
    modifies: bool = False,
    approval: bool | None = None,
    capabilities: tuple[str, ...] = (),
) -> Task:
    return Task(
        id=id,
        key=id,
        title=id,
        kind=kind,
        depends_on=list(depends_on),
        modifies=modifies,
        requires_approval=modifies if approval is None else approval,
        capabilities=list(capabilities),
    )


def plan(*tasks: Task, approvals: tuple[str, ...] = (), **fields: object) -> ExecutionPlan:
    analysis = RuleBasedInterpreter().analyze("add a page", [], NO_CONTEXT)
    values: dict[str, object] = {
        "plan_id": "p",
        "status": PlanStatus.READY,
        "request": "r",
        "analysis": analysis,
        "goal": "g",
        "context": NO_CONTEXT,
        "tasks": list(tasks),
        "approvals": [Approval(task=a, action="x") for a in approvals],
        "validation_steps": ["run tests"],
        "expected_result": "done",
    }
    values.update(fields)
    return ExecutionPlan.model_validate(values)


def codes(report) -> set[str]:  # type: ignore[no-untyped-def]
    return {issue.code for issue in report.errors}


VALIDATOR = PlanValidator(CapabilityCatalog(["filesystem", "terminal"]), max_tasks=5)


def test_a_correct_plan_is_valid() -> None:
    report = VALIDATOR.validate(
        plan(
            task("T01", TaskKind.ANALYZE),
            task("T02", TaskKind.IMPLEMENT, "T01", modifies=True, capabilities=("filesystem",)),
            task("T03", TaskKind.VERIFY, "T02", capabilities=("terminal",)),
            approvals=("T02",),
        )
    )
    assert report.valid and report.errors == []


@pytest.mark.parametrize(
    ("tasks", "approvals", "expected"),
    [
        ((), (), {"empty"}),
        ((task("T01", TaskKind.ANALYZE), task("T01", TaskKind.REPORT)), (), {"duplicate_id"}),
        ((task("T01", TaskKind.ANALYZE, "T09"),), (), {"unknown_dependency"}),
        ((task("T01", TaskKind.DESIGN, "T02"), task("T02", TaskKind.DESIGN, "T01")), (), {"cycle"}),
        ((task("T01", TaskKind.DESIGN, "T02"), task("T02", TaskKind.ANALYZE)), (), {"order"}),
        (
            (
                task("T01", TaskKind.IMPLEMENT, modifies=True, approval=False),
                task("T02", TaskKind.VERIFY, "T01"),
            ),
            (),
            {"missing_approval", "unlisted_approval"},
        ),
        ((task("T01", TaskKind.IMPLEMENT, modifies=True),), ("T01",), {"unverified_change"}),
        ((task("T01", TaskKind.ANALYZE, capabilities=("teleport",)),), (), {"unknown_capability"}),
        (tuple(task(f"T0{i}", TaskKind.ANALYZE) for i in range(1, 7)), (), {"too_many_tasks"}),
    ],
    ids=[
        "empty",
        "duplicate",
        "unknown-dep",
        "cycle",
        "order",
        "approval",
        "unverified",
        "capability",
        "size",
    ],
)
def test_broken_plans_are_reported(tasks, approvals, expected) -> None:  # type: ignore[no-untyped-def]
    report = VALIDATOR.validate(plan(*tasks, approvals=approvals))
    assert not report.valid and codes(report) == expected


def test_disabled_capability_is_only_a_warning() -> None:
    report = VALIDATOR.validate(plan(task("T01", TaskKind.REVIEW, capabilities=("git",))))
    assert report.valid and [w.code for w in report.warnings] == ["unavailable_capability"]


def test_a_ready_plan_cannot_have_blocking_questions() -> None:
    question = Question(id="Q1", text="Which one?")
    report = VALIDATOR.validate(plan(task("T01", TaskKind.ANALYZE), questions=[question]))
    assert codes(report) == {"blocking_questions"}


def test_clarification_plans_need_questions_only() -> None:
    assert not VALIDATOR.validate(plan(status=PlanStatus.NEEDS_CLARIFICATION)).valid
    asking = plan(status=PlanStatus.NEEDS_CLARIFICATION, questions=[Question(id="Q1", text="Which one?")])
    assert VALIDATOR.validate(asking).valid


def test_missing_validation_steps_and_result_are_warnings() -> None:
    report = VALIDATOR.validate(plan(task("T01", TaskKind.ANALYZE), validation_steps=[], expected_result=""))
    assert report.valid and {w.code for w in report.warnings} == {"no_validation_steps", "no_expected_result"}
