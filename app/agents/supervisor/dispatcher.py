"""Delegation of one attempt to one agent: under the task's deadline, propagating cancellation, and
containing crashes (an agent's exception is a failed result, never a crash of the Supervisor)."""

import asyncio
import logging

from app.agents.base.specialist import AgentResult, Assignment, SpecialistAgent
from app.agents.supervisor.scheduler import Deadline
from app.runtime import ExecutionContext, ToolInvoker

logger = logging.getLogger(__name__)


class Dispatcher:
    async def dispatch(
        self,
        agent: SpecialistAgent,
        assignment: Assignment,
        context: ExecutionContext,
        tools: ToolInvoker,
        deadline: Deadline,
    ) -> AgentResult:
        remaining = deadline.remaining()
        if remaining <= 0:
            return AgentResult(ok=False, error="No time left in the task's budget", timed_out=True)
        try:
            async with asyncio.timeout(remaining):
                return await agent.run(assignment, context, tools)
        except TimeoutError:
            return AgentResult(
                ok=False,
                error=f"Agent {agent.profile.name!r} did not finish within {remaining:.0f}s",
                transient=True,
                timed_out=True,
            )
        except asyncio.CancelledError:
            raise  # the Runtime cancelled the execution: no retry, no report of a failure
        except Exception as exc:
            logger.exception("Agent %s crashed on task %s", agent.profile.name, assignment.task.id)
            return AgentResult(
                ok=False, error=f"Agent {agent.profile.name!r} crashed: {type(exc).__name__}: {exc}"
            )
