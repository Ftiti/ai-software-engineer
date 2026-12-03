"""Run a request through the agent runtime, from the terminal.

The runtime gathers memory and knowledge, plans, asks your approval before every task that changes the
project, runs the tasks with tools (the LLM chooses them) and answers. Events are printed as they happen.

Usage:
    uv run python scripts/run_request.py "explain how the tool manager executes a tool"
    uv run python scripts/run_request.py "add a docstring to scripts/test_agent.py" --session s1
    uv run python scripts/run_request.py --history s1
    uv run python scripts/run_request.py --resume <execution_id>
    uv run python scripts/run_request.py "..." --yes        # approve every task (careful)

The tool loop needs a model that can call tools: RUNTIME_LLM_MODEL=llama3.1:8b with Ollama.
"""

import argparse
import asyncio
import sys

from app.agents.supervisor import AgentAssigned, AgentCompleted, AgentFailed, PlanReviewed, TaskRetried
from app.config import get_settings
from app.container import build_runtime
from app.runtime import (
    AgentRuntime,
    ApprovalRequested,
    Execution,
    ExecutionRecord,
    ExecutionResult,
    KnowledgeRetrieved,
    MemoryLoaded,
    PlanCreated,
    RuntimeEvent,
    RuntimeState,
    StateChanged,
    TaskFailed,
    TaskSkipped,
    TaskStarted,
    ToolExecuted,
)


async def show(event: RuntimeEvent) -> None:
    match event:
        case StateChanged():
            print(f"  · {event.previous} → {event.current}")
        case MemoryLoaded() | KnowledgeRetrieved():
            note = f" ({'; '.join(event.warnings)})" if event.warnings else ""
            print(f"  · {event.type}: {event.pieces} piece(s), {event.characters} chars{note}")
        case PlanCreated():
            print(f"  · plan {event.plan_id[:12]} {event.status}: {event.tasks} task(s)")
        case TaskStarted():
            print(f"  ▶ {event.task_id} {event.title} [{event.handler}]")
        case ToolExecuted():
            status = "ok" if event.ok else f"error: {(event.error or '')[:120]}"
            print(f"      {event.tool} ({event.duration_ms} ms) {status}")
        case TaskFailed() | TaskSkipped():
            print(f"  ✗ {event.task_id}: {event.reason[:200]}")
        case PlanReviewed():
            print("  · supervisor: " + ", ".join(f"{t}→{a}" for t, a in event.assignments.items()))
            for warning in event.warnings:
                print(f"    ! {warning}")
        case AgentAssigned():
            print(f"    {event.task_id} → {event.agent} (attempt {event.attempt}, {event.selector})")
        case AgentCompleted():
            print(f"    {event.agent} done in {event.duration_ms / 1000:.1f}s, {event.tool_calls} tool calls")
        case AgentFailed():
            kind = "temporary" if event.transient else "permanent"
            print(f"    {event.agent} failed ({kind}): {event.error[:160]}")
        case TaskRetried():
            print(f"    retry {event.task_id}: {event.previous_agent} → {event.agent}")
        case ApprovalRequested():
            print(f"  ? {event.task_id} needs approval: {event.action}")
        case _:
            pass


async def drive(runtime: AgentRuntime, result: ExecutionResult, approve_all: bool) -> ExecutionResult:
    """Answer the runtime's questions and approvals on the terminal until the execution ends."""
    while result.state is RuntimeState.WAITING:
        if result.questions:
            answers = {q.id: input(f"\n{q.id}: {q.text} {q.suggestions or ''}\n> ") for q in result.questions}
            result = await runtime.resume(result.execution_id, answers=answers)
            continue
        approvals = {}
        for approval in result.pending_approvals:
            if approve_all:
                approvals[approval.task_id] = True
                continue
            reply = input(f"\nApprove {approval.task_id} {approval.title}?\n  {approval.action}\n[y/N] ")
            approvals[approval.task_id] = reply.strip().lower() in ("y", "yes", "o", "oui")
        result = await runtime.resume(result.execution_id, approvals=approvals)
    return result


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("request", nargs="?")
    parser.add_argument("--session", default="default")
    parser.add_argument("--path", default=".", help="project folder, relative to FS_WORKSPACE_ROOT")
    parser.add_argument("--history", metavar="SESSION", help="list the executions of a session")
    parser.add_argument("--resume", metavar="EXECUTION_ID", help="continue a waiting execution")
    parser.add_argument("--yes", action="store_true", help="approve every task that changes the project")
    args = parser.parse_args(argv[1:])
    settings = get_settings()
    runtime = await build_runtime(settings)
    runtime.events.subscribe(RuntimeEvent, show)
    try:
        if args.history:
            for item in await runtime.history(args.history):
                print(
                    f"{item.execution_id}  {item.state:9}  {item.updated_at:%Y-%m-%d %H:%M}  {item.request}"
                )
            return 0
        if args.resume:
            record = await runtime.get(args.resume)
            result = await drive(runtime, _waiting(record), args.yes)
        elif args.request:
            model = settings.runtime_llm_model or "(LLM_MODEL)"
            print(f"Request: {args.request}\nSession: {args.session} · tool-loop model: {model}\n")
            result = await drive(
                runtime, await runtime.submit(args.request, session=args.session, path=args.path), args.yes
            )
        else:
            parser.print_help()
            return 2
        print(f"\n=== {result.state} (execution {result.execution_id}) ===\n{result.response}")
        for warning in result.warnings:
            print(f"warning: {warning}")
        return 0 if result.state is RuntimeState.COMPLETED else 1
    finally:
        await runtime.close()


def _waiting(record: ExecutionRecord) -> ExecutionResult:
    return Execution.from_record(record).result()


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv)))
