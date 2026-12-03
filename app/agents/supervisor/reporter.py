"""The final execution report, as the Runtime's response writer.

The report is built from the Runtime's task states (the source of truth) and the monitor's records (agents,
attempts, durations, changes). The text is a short narrative written by the LLM from those facts (or a
template when the LLM cannot), followed by a factual table that never depends on the LLM.
"""

import asyncio
import json
from collections.abc import Sequence

from langchain_core.messages import HumanMessage

from app.agents.supervisor.monitor import ExecutionMonitor
from app.agents.supervisor.prompts import REPORT_PROMPT
from app.agents.supervisor.schemas import ExecutionReport, TaskRecord
from app.providers.llm import LLMProvider
from app.runtime import ExecutionContext, TaskRun, TaskState, WrittenResponse

STATES = {
    TaskState.COMPLETED: "succeeded",
    TaskState.FAILED: "failed",
    TaskState.SKIPPED: "skipped",
    TaskState.REJECTED: "rejected",
    TaskState.PENDING: "not run",
    TaskState.WAITING_APPROVAL: "waiting for approval",
    TaskState.RUNNING: "interrupted",
}


class SupervisorReporter:
    def __init__(
        self,
        monitor: ExecutionMonitor,
        *,
        llm: LLMProvider | None = None,
        timeout: float = 60.0,
        model: str | None = None,
    ) -> None:
        self._monitor = monitor
        self._llm = llm
        self._timeout = timeout
        self._model = model

    def build(self, context: ExecutionContext, runs: Sequence[TaskRun]) -> ExecutionReport:
        recorded = self._monitor.records(context.execution_id)
        plan = context.plan
        tasks: list[TaskRecord] = []
        for run in runs:
            task = plan.task(run.task_id) if plan else None
            record = recorded.get(run.task_id) or TaskRecord(
                task_id=run.task_id,
                title=task.title if task else run.task_id,
                kind=task.kind if task else "",
                modifies=task.modifies if task else False,
            )
            update: dict[str, object] = {"state": STATES[run.state]}
            if run.state is not TaskState.COMPLETED and run.error and not record.recommendation:
                update["recommendation"] = run.error
            if not record.summary and run.output:
                update["summary"] = run.output
            tasks.append(record.model_copy(update=update))
        failures = [
            f"{t.task_id} {t.title}: {t.recommendation or 'failed'}" for t in tasks if t.state == "failed"
        ]
        skipped = [t for t in tasks if t.state in ("skipped", "rejected")]
        unverified = [t.task_id for t in tasks if t.unverified]
        next_steps = [
            f"Fix {t.task_id}: {t.recommendation}" for t in tasks if t.state == "failed" and t.recommendation
        ]
        next_steps += [
            f"Check the changes of {task_id}: no successful write was recorded" for task_id in unverified
        ]
        next_steps += [f"{t.task_id} was {t.state}: run the request again when ready" for t in skipped[:3]]
        return ExecutionReport(
            execution_id=context.execution_id,
            objective=context.request,
            plan_id=plan.plan_id if plan else "",
            outcome="failed" if failures else "completed",
            tasks=tasks,
            changes=list(dict.fromkeys(c for t in tasks for c in t.changes)),
            failures=failures,
            retries=sum(max(0, len(t.attempts) - 1) for t in tasks),
            unverified=unverified,
            warnings=list(context.warnings),
            next_steps=next_steps,
            agents_used=sorted({a.agent for t in tasks for a in t.attempts}),
            duration_ms=sum(t.duration_ms for t in tasks),
        )

    async def write(self, context: ExecutionContext, runs: Sequence[TaskRun]) -> WrittenResponse:
        report = self.build(context, runs)
        await self._monitor.report_produced(
            context, report.outcome, len(report.tasks), len(report.failures), report.retries
        )
        table = render_table(report)
        warnings: list[str] = []
        narrative, method = None, "template"
        if self._llm is not None:
            try:
                narrative = await self._narrate(report)
                method = "llm"
            except Exception as exc:  # slow or unavailable: the facts are still reported
                reason = "timed out" if isinstance(exc, TimeoutError) else str(exc)
                warnings.append(f"The LLM could not write the report ({reason}); summary used")
        text = f"{narrative or template(report)}\n\n{table}"
        return WrittenResponse(text=text, method="llm" if method == "llm" else "template", warnings=warnings)

    async def _narrate(self, report: ExecutionReport) -> str:
        facts = report.model_dump(mode="json", exclude={"execution_id"})
        for task in facts["tasks"]:
            task["summary"] = task["summary"][:600]
        prompt = REPORT_PROMPT.format(
            objective=report.objective, facts=json.dumps(facts, ensure_ascii=False)[:12000]
        )
        model = self._llm.chat_model(model=self._model, temperature=0.2) if self._llm else None
        assert model is not None
        reply = await asyncio.wait_for(model.ainvoke([HumanMessage(content=prompt)]), self._timeout)
        text = reply.content if isinstance(reply.content, str) else str(reply.content)
        if not text.strip():
            raise ValueError("empty report")
        return text.strip()


def template(report: ExecutionReport) -> str:
    done = sum(t.state == "succeeded" for t in report.tasks)
    lines = [f"{done}/{len(report.tasks)} task(s) succeeded for: {report.objective.strip()[:200]}"]
    if report.changes:
        lines.append(f"Changed: {', '.join(report.changes)}")
    lines += [f"Failed: {failure}" for failure in report.failures]
    if report.retries:
        lines.append(f"Retries: {report.retries}")
    lines += [f"Next: {step}" for step in report.next_steps]
    return "\n".join(lines)


def render_table(report: ExecutionReport) -> str:
    rows = ["| Task | Agent | Result | Attempts | Duration |", "|---|---|---|---|---|"]
    for task in report.tasks:
        result = task.state + (" (unverified)" if task.unverified else "")
        rows.append(
            f"| {task.task_id} {task.title} | {task.agent or '-'} | {result} | {len(task.attempts)} | "
            f"{task.duration_ms / 1000:.1f}s |"
        )
    return "\n".join(rows)
