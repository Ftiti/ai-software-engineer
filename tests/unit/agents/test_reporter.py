"""The execution report: structure, table, LLM narrative and template fallback (FR-008, SC-003)."""

from app.agents.base.specialist import AgentResult
from app.runtime import ExecutionContext, PlanStatus, TaskRun, TaskState, WorkPlan
from tests.unit.agents.conftest import CONTEXT, NoTools, chat, supervisor, task, team

PLAN = WorkPlan(
    plan_id="p1",
    status=PlanStatus.READY,
    goal="fix login",
    tasks=[task("T1", "analyze"), task("T2", "fix", "T1", modifies=True), task("T3", "verify", "T2")],
)


async def run_plan(sup, context: ExecutionContext) -> list[TaskRun]:  # type: ignore[no-untyped-def]
    t1 = await sup.run(PLAN.tasks[0], context, NoTools())
    t2 = await sup.run(PLAN.tasks[1], context, NoTools())
    return [
        TaskRun(task_id="T1", state=TaskState.COMPLETED, output=t1.output),
        TaskRun(task_id="T2", state=TaskState.FAILED, error=t2.error),
        TaskRun(task_id="T3", state=TaskState.SKIPPED, error="depends on T2, which failed"),
    ]


async def test_report_structure_and_text_without_llm() -> None:
    sup = supervisor(team(coder=lambda a: AgentResult(ok=False, error="tests do not compile")))
    context = CONTEXT.evolve(plan=PLAN)
    runs = await run_plan(sup, context)
    report = sup.reporter.build(context, runs)
    assert (report.outcome, report.plan_id, report.retries) == ("failed", "p1", 0)
    assert [(t.task_id, t.state, t.agent) for t in report.tasks] == [
        ("T1", "succeeded", "architect"),
        ("T2", "failed", "coder"),
        ("T3", "skipped", None),
    ]
    assert report.failures[0].startswith("T2 fix T2: it changes the project")
    assert any("T3 was skipped" in step for step in report.next_steps)
    assert report.agents_used == ["architect", "coder"]
    written = await sup.reporter.write(context, runs)
    assert written.method == "template" and written.text.startswith(
        "1/3 task(s) succeeded for: fix the login bug"
    )
    assert "| T2 fix T2 | coder | failed | 1 |" in written.text


async def test_llm_narrative_above_the_facts_and_fallback() -> None:
    sup = supervisor(team(), llm=chat("The login bug is fixed and verified."))
    context = CONTEXT.evolve(plan=PLAN)
    runs = await run_plan(sup, context)
    written = await sup.reporter.write(context, runs)
    assert written.method == "llm" and written.text.startswith("The login bug is fixed")
    assert "| Task | Agent | Result | Attempts | Duration |" in written.text  # facts never depend on the LLM
    failing = supervisor(team(), llm=chat())  # the model answers nothing
    fallback = await failing.reporter.write(context, runs)
    assert fallback.method == "template" and "could not write the report" in fallback.warnings[0]
