"""The final response: written by the LLM within a time limit, or by a template when it cannot."""

import asyncio
from collections.abc import Sequence

from langchain_core.messages import HumanMessage

from app.providers.llm import LLMProvider
from app.runtime.context import ExecutionContext
from app.runtime.ports import ResponseWriter
from app.runtime.prompts import RESPONSE_PROMPT
from app.runtime.schemas import TaskRun, WrittenResponse
from app.runtime.state import TaskState

STATE_WORDS = {
    TaskState.COMPLETED: "done",
    TaskState.FAILED: "failed",
    TaskState.SKIPPED: "skipped",
    TaskState.REJECTED: "refused by the developer",
    TaskState.PENDING: "not run",
    TaskState.WAITING_APPROVAL: "waiting for approval",
    TaskState.RUNNING: "interrupted",
}


def task_lines(context: ExecutionContext, runs: Sequence[TaskRun], output_chars: int = 600) -> list[str]:
    plan = context.plan
    lines = []
    for run in runs:
        task = plan.task(run.task_id) if plan else None
        title = task.title if task else run.task_id
        detail = run.output.strip() or (run.error or "")
        if run.state is TaskState.FAILED and run.error:
            detail = run.error
        line = f"- {run.task_id} {title}: {STATE_WORDS[run.state]}"
        lines.append(line + (f"\n  {detail[:output_chars]}" if detail else ""))
    return lines


class TemplateResponseWriter:
    async def write(self, context: ExecutionContext, runs: Sequence[TaskRun]) -> WrittenResponse:
        done = sum(r.state is TaskState.COMPLETED for r in runs)
        head = f"{done}/{len(runs)} task(s) done for: {context.request.strip()[:200]}"
        if context.plan and context.plan.goal:
            head += f"\nGoal: {context.plan.goal}"
        return WrittenResponse(text="\n".join([head, *task_lines(context, runs)]), method="template")


class LLMResponseWriter:
    def __init__(self, llm: LLMProvider, *, model: str | None = None, timeout: float = 60.0) -> None:
        self._llm = llm
        self._model = model
        self._timeout = timeout

    async def write(self, context: ExecutionContext, runs: Sequence[TaskRun]) -> WrittenResponse:
        failed = any(r.state is TaskState.FAILED for r in runs)
        prompt = RESPONSE_PROMPT.format(
            request=context.request,
            state="some tasks failed" if failed else "completed",
            results="\n".join(task_lines(context, runs, 1500)) or "(no task)",
            warnings=f"\n# Warnings\n{'; '.join(context.warnings)}" if context.warnings else "",
        )
        model = self._llm.chat_model(model=self._model, temperature=0.2)
        reply = await asyncio.wait_for(model.ainvoke([HumanMessage(content=prompt)]), self._timeout)
        text = reply.content if isinstance(reply.content, str) else str(reply.content)
        if not text.strip():
            raise ValueError("the LLM returned an empty response")
        return WrittenResponse(text=text.strip(), method="llm")


class FallbackResponseWriter:
    def __init__(self, primary: ResponseWriter, fallback: ResponseWriter) -> None:
        self._primary = primary
        self._fallback = fallback

    async def write(self, context: ExecutionContext, runs: Sequence[TaskRun]) -> WrittenResponse:
        try:
            return await self._primary.write(context, runs)
        except Exception as exc:  # slow or unavailable model: the developer still gets an answer
            reason = "timed out" if isinstance(exc, TimeoutError) else str(exc)
            written = await self._fallback.write(context, runs)
            return written.model_copy(
                update={"warnings": [f"The LLM could not write the response ({reason}); summary used"]}
            )
