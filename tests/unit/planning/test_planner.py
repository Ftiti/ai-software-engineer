"""The Planner end to end with a fake LLM: User Stories 1, 2 and 4, determinism, no execution."""

import time

import pytest

from app.planning import explain
from app.planning.exceptions import InvalidRequest
from app.planning.schemas import PlanStatus, WorkKind
from tests.unit.planning.conftest import MakePlanner, StaticContext
from tests.unit.planning.samples import AUTH_QUESTION, DJANGO, MIXED, NEST, UNTESTED, llm_answer

# -- US1: a request becomes a plan ------------------------------------------------------------------


async def test_feature_plan_structure(make_planner: MakePlanner) -> None:
    plan = await make_planner(llm_answer(), context=DJANGO).plan("create authentication")
    assert plan.status is PlanStatus.READY and plan.strategy == "feature"
    assert plan.goal == "Add token authentication"
    assert [t.id for t in plan.tasks] == [f"T{i:02d}" for i in range(1, 12)]
    inspections = [t for t in plan.tasks if t.kind == "inspect"]
    assert [t.targets for t in inspections] == [["routes"], ["models"], ["security"]]
    design = next(t for t in plan.tasks if t.key == "design")
    assert design.depends_on == [t.id for t in inspections]  # designed after every inspection
    assert {s.index: s.tasks for s in plan.stages}[1] == [t.id for t in inspections]  # in parallel
    assert plan.critical_path[0] == "T01" and plan.critical_path[-1] == plan.tasks[-1].id
    assert set(plan.required_capabilities) == {
        "code_intelligence",
        "filesystem",
        "git",
        "knowledge",
        "project",
        "terminal",
    }
    assert plan.estimate is not None and plan.estimate.min_minutes > 0
    every_reason = {d.reason for d in plan.dependencies}
    assert {
        "after-analysis",
        "after-inspection",
        "after-preparation",
        "after-change",
        "wrap-up",
    } <= every_reason


async def test_modifying_tasks_require_approval(make_planner: MakePlanner) -> None:
    plan = await make_planner(llm_answer(), context=DJANGO).plan("create authentication")
    modifying = {t.key for t in plan.tasks if t.modifies}
    assert modifying == {"implement", "tests", "document"}
    assert all(t.requires_approval for t in plan.tasks if t.modifies)
    assert not any(t.requires_approval for t in plan.tasks if not t.modifies)
    assert plan.approvals[0].action.startswith("implement: Implement:")


async def test_same_request_same_plan(make_planner: MakePlanner) -> None:
    planner = make_planner(llm_answer(), context=DJANGO)
    first = await planner.plan("create authentication")
    second = await planner.plan("create authentication")
    assert first == second and len(first.plan_id) == 12
    other = await make_planner(llm_answer(), context=NEST).plan("create authentication")
    assert other.plan_id != first.plan_id  # another project, another plan


async def test_planning_is_fast(make_planner: MakePlanner) -> None:
    planner = make_planner(context=MIXED)
    analysis = await planner.analyze("add a CSV export of invoices")
    start = time.perf_counter()
    for _ in range(20):
        planner.build(analysis, MIXED)
    assert (time.perf_counter() - start) / 20 < 1.0  # NFR-006, the LLM excluded


# -- US2: ask before guessing -----------------------------------------------------------------------


async def test_blocking_questions_then_answers(make_planner: MakePlanner) -> None:
    llm_first = llm_answer(questions=[AUTH_QUESTION], confidence=0.7)
    llm_second = llm_answer(goal="Add JWT token authentication", assumptions=["Tokens expire after 1 hour"])
    planner = make_planner(llm_first, llm_second, context=DJANGO)

    asking = await planner.plan("add authentication")
    assert asking.status is PlanStatus.NEEDS_CLARIFICATION and asking.tasks == []
    assert asking.questions[0].id == "Q1" and "token (JWT)" in asking.questions[0].suggestions
    assert "Q1: Which authentication method" in explain(asking)

    ready = await planner.plan("add authentication", answers={"Q1": "token (JWT)", "Q9": "ignored"})
    assert ready.status is PlanStatus.READY and ready.goal == "Add JWT token authentication"
    assert ready.assumptions == ["Tokens expire after 1 hour"]
    assert "Answer to unknown question 'Q9' was ignored" in ready.warnings


async def test_answers_reach_the_llm_with_their_question(make_planner: MakePlanner) -> None:
    from tests.conftest import fake_llm

    llm = fake_llm(llm_answer(questions=[AUTH_QUESTION]), llm_answer())
    planner = make_planner(llm=llm, context=DJANGO)
    await planner.plan("add authentication")
    await planner.plan("add authentication", answers={"Q1": "social login"})
    assert '"question": "Which authentication method should be used?", "answer": "social login"' in (
        llm.received[1][1].content
    )


@pytest.mark.parametrize("request_text", ["", "   ", "???", "12 3"])
async def test_meaningless_requests_are_refused(make_planner: MakePlanner, request_text: str) -> None:
    with pytest.raises(InvalidRequest):
        await make_planner(context=DJANGO).plan(request_text)


async def test_off_topic_requests_are_refused(make_planner: MakePlanner) -> None:
    answer = llm_answer(on_topic=False, rejection_reason="it asks for a cooking recipe", kind="other")
    with pytest.raises(InvalidRequest, match="cooking recipe"):
        await make_planner(answer, context=DJANGO).plan("how do I bake bread?")


async def test_long_requests_are_truncated(make_planner: MakePlanner) -> None:
    planner = make_planner(context=DJANGO)
    plan = await planner.plan("fix the crash " + "x" * 5000)
    assert len(plan.request) == 4000 and any("truncated to 4000" in w for w in plan.warnings)


# -- US4: plans adapted to the real project --------------------------------------------------------


async def test_plans_use_the_projects_own_commands(make_planner: MakePlanner) -> None:
    django = await make_planner(llm_answer(), context=DJANGO).plan("create authentication")
    nest = await make_planner(llm_answer(), context=NEST).plan("create authentication")
    run_django = next(t for t in django.tasks if t.key == "run-tests")
    run_nest = next(t for t in nest.tasks if t.key == "run-tests")
    assert run_django.description == "Run `python manage.py test`." and run_django.targets == [
        "python manage.py test"
    ]
    assert run_nest.description == "Run `npm test`."
    assert "Django" in django.tasks[0].description and "NestJS" in nest.tasks[0].description


async def test_without_context_the_plan_is_generic(make_planner: MakePlanner) -> None:
    plan = await make_planner(llm_answer(), context=None).plan("create authentication")
    assert not plan.context.available
    assert next(t for t in plan.tasks if t.key == "run-tests").description == "Run the project's test suite."
    assert plan.estimate is not None and plan.estimate.confidence == round(0.9 * 0.7, 2)
    assert any("not analyzed" in r.description for r in plan.risks)


async def test_projects_without_tests_get_a_risk(make_planner: MakePlanner) -> None:
    plan = await make_planner(llm_answer(), context=UNTESTED).plan("create authentication")
    assert any("no automated tests" in r.description and r.impact == "high" for r in plan.risks)


async def test_monorepo_risk(make_planner: MakePlanner) -> None:
    plan = await make_planner(llm_answer(), context=MIXED).plan("create authentication")
    assert any("3 units" in r.description for r in plan.risks)


async def test_the_context_is_read_for_the_requested_path(make_planner: MakePlanner) -> None:
    provider = StaticContext(DJANGO)
    await make_planner(llm_answer(), provider=provider).plan("create authentication", path="backend")
    assert set(provider.paths) == {"backend"}


# -- No execution -----------------------------------------------------------------------------------


async def test_rules_only_planner_needs_no_llm(make_planner: MakePlanner) -> None:
    plan = await make_planner(context=DJANGO).plan("fix the crash when the cart is empty")
    assert plan.analysis.interpreter == "rules" and plan.analysis.kind is WorkKind.BUG_FIX
    assert plan.status is PlanStatus.READY
