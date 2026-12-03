"""Agent selection: rules first, the LLM only when the rules cannot decide, a deterministic last resort.

* :class:`RuleSelector` chooses when exactly one agent has the best score among those made for the task's
  kind;
* :class:`LLMSelector` is asked on a tie, or when no agent is made for the kind (then among every allowed
  agent); its answer must name one of those candidates;
* :class:`FallbackSelection` takes the best score, then the name (with a note).

:class:`CompositeSelector` asks the strategies in order; any strategy can be added, removed or replaced.
"""

import asyncio
import json
import re
from collections.abc import Sequence
from typing import Protocol

from langchain_core.messages import HumanMessage

from app.agents.supervisor.prompts import SELECTION_PROMPT
from app.agents.supervisor.schemas import Candidate, Selection, Skip
from app.providers.llm import LLMProvider
from app.runtime import ExecutionContext, WorkTask

_JSON = re.compile(r"\{.*\}", re.DOTALL)


class SelectionStrategy(Protocol):
    name: str

    async def select(
        self, task: WorkTask, candidates: Sequence[Candidate], context: ExecutionContext
    ) -> Selection | Skip: ...


def contenders(candidates: Sequence[Candidate]) -> list[Candidate]:
    """The candidates worth choosing between: the best-scored of those made for the kind, or all."""
    made_for = [c for c in candidates if c.handles_kind]
    if not made_for:
        return list(candidates)
    best = max(c.score for c in made_for)
    return [c for c in made_for if c.score == best]


class RuleSelector:
    name = "rules"

    async def select(
        self, task: WorkTask, candidates: Sequence[Candidate], context: ExecutionContext
    ) -> Selection | Skip:
        made_for = [c for c in candidates if c.handles_kind]
        if not made_for:
            return Skip(reason=f"no agent is made for {task.kind!r} tasks")
        tied = contenders(candidates)
        if len(tied) > 1:
            return Skip(reason=f"rules tie between {', '.join(c.agent for c in tied)}")
        choice = tied[0]
        return Selection(agent=choice.agent, reason="; ".join(choice.reasons), selector="rules")


class LLMSelector:
    name = "llm"

    def __init__(self, llm: LLMProvider, *, timeout: float = 20.0, model: str | None = None) -> None:
        self._llm = llm
        self._timeout = timeout
        self._model = model

    async def select(
        self, task: WorkTask, candidates: Sequence[Candidate], context: ExecutionContext
    ) -> Selection | Skip:
        pool = contenders(candidates)
        if not pool:
            return Skip(reason="no candidate")
        if len(pool) == 1:
            return Selection(agent=pool[0].agent, reason="the only allowed agent", selector="llm")
        prompt = SELECTION_PROMPT.format(
            task_id=task.id,
            title=task.title,
            kind=task.kind,
            modifies="yes" if task.modifies else "no",
            description=task.description,
            candidates="\n".join(f"- {c.agent}: {c.description}" for c in pool),
        )
        try:
            model = self._llm.chat_model(model=self._model, temperature=0.0)
            reply = await asyncio.wait_for(model.ainvoke([HumanMessage(content=prompt)]), self._timeout)
        except TimeoutError:
            return Skip(reason=f"the LLM did not choose within {self._timeout:g}s")
        except Exception as exc:  # the provider is down or misconfigured
            return Skip(reason=f"the LLM could not choose: {exc}")
        text = reply.content if isinstance(reply.content, str) else str(reply.content)
        match = _JSON.search(text)
        try:
            answer = json.loads(match.group(0)) if match else {}
        except ValueError:
            answer = {}
        agent = str(answer.get("agent", "")).strip().lower()
        if agent not in {c.agent for c in pool}:
            return Skip(reason=f"the LLM named {agent or 'no agent'!r}, which is not a candidate")
        return Selection(agent=agent, reason=str(answer.get("reason", ""))[:300], selector="llm")


class FallbackSelection:
    name = "fallback"

    async def select(
        self, task: WorkTask, candidates: Sequence[Candidate], context: ExecutionContext
    ) -> Selection | Skip:
        pool = contenders(candidates)
        if not pool:
            return Skip(reason="no agent is allowed to do this task")
        choice = pool[0]
        return Selection(agent=choice.agent, reason="best score, then name", selector="fallback")


class CompositeSelector:
    def __init__(self, strategies: Sequence[SelectionStrategy]) -> None:
        self.strategies = list(strategies)
        self.name = "+".join(s.name for s in self.strategies)

    async def select(
        self, task: WorkTask, candidates: Sequence[Candidate], context: ExecutionContext
    ) -> Selection | Skip:
        notes: list[str] = []
        for strategy in self.strategies:
            answer = await strategy.select(task, candidates, context)
            if isinstance(answer, Selection):
                return answer.model_copy(update={"notes": [*notes, *answer.notes]})
            notes.append(f"{strategy.name}: {answer.reason}")
        return Skip(reason="; ".join(notes) or "no strategy")
