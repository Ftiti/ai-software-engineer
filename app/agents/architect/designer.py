"""The architecture proposal: written by the LLM from the facts, or by a template from the same facts.

The LLM receives the facts and the deterministic strategy and answers JSON (proposal, decisions,
alternatives). Invalid JSON keeps the text as the proposal; a failure or a timeout uses the template. The
LLM never changes the facts, the sequence, the risks, the estimate or the acceptance criteria.
"""

import asyncio
import json
import re
from typing import Any

from langchain_core.messages import HumanMessage

from app.agents.architect.prompts import DESIGN_PROMPT
from app.agents.architect.schemas import (
    ArchitectureFacts,
    ComplexityEstimate,
    DependencyAnalysis,
    Impact,
    Smell,
    Strategy,
    TechnicalDesign,
)
from app.providers.llm import LLMProvider
from app.runtime import WorkTask

_JSON = re.compile(r"\{.*\}", re.DOTALL)


class Designer:
    def __init__(self, llm: LLMProvider | None, *, timeout: float = 90.0, model: str | None = None) -> None:
        self._llm = llm
        self._timeout = timeout
        self._model = model

    async def design(
        self,
        task: WorkTask,
        request: str,
        facts: ArchitectureFacts,
        analysis: DependencyAnalysis,
        impact: Impact | None,
        smells: list[Smell],
        strategy: Strategy,
        estimate: ComplexityEstimate,
        *,
        timeout: float | None = None,
    ) -> TechnicalDesign:
        fallback = template(task, analysis, impact, smells, strategy, estimate)
        if self._llm is None:
            return fallback
        compact = facts_json(facts, analysis, impact, smells, strategy, estimate)
        prompt = DESIGN_PROMPT.format(
            task_id=task.id,
            title=task.title,
            description=task.description,
            request=request,
            facts=compact,
        )
        limit = min(self._timeout, timeout) if timeout else self._timeout
        try:
            model = self._llm.chat_model(model=self._model, temperature=0.2)
            reply = await asyncio.wait_for(model.ainvoke([HumanMessage(content=prompt)]), limit)
        except TimeoutError:
            return fallback.model_copy(update={"warnings": [f"The LLM did not answer within {limit:g}s"]})
        except Exception as exc:  # the provider is down or misconfigured
            return fallback.model_copy(update={"warnings": [f"The LLM is unavailable: {exc}"]})
        text = reply.content if isinstance(reply.content, str) else str(reply.content)
        return parse(text, fallback)


def parse(text: str, fallback: TechnicalDesign) -> TechnicalDesign:
    match = _JSON.search(text)
    try:
        data: Any = json.loads(match.group(0)) if match else None
    except ValueError:
        data = None
    if isinstance(data, dict) and str(data.get("proposal", "")).strip():
        return TechnicalDesign(
            proposal=str(data["proposal"]).strip(),
            decisions=[str(d) for d in data.get("decisions", []) if str(d).strip()][:10]
            or fallback.decisions,
            alternatives=[str(a) for a in data.get("alternatives", []) if str(a).strip()][:6],
            method="llm",
        )
    if text.strip():
        return TechnicalDesign(
            proposal=text.strip()[:4000],
            decisions=fallback.decisions,
            method="llm",
            warnings=["The LLM did not answer in JSON: its text is used as the proposal"],
        )
    return fallback.model_copy(update={"warnings": ["The LLM gave an empty answer"]})


def template(
    task: WorkTask,
    analysis: DependencyAnalysis,
    impact: Impact | None,
    smells: list[Smell],
    strategy: Strategy,
    estimate: ComplexityEstimate,
) -> TechnicalDesign:
    components = impact.components if impact else []
    lines = [f"**Goal**: {task.title}."]
    if components:
        lines.append(f"The change touches {len(components)} component(s): {', '.join(components)}.")
        lines.append("Change them in dependency order (dependencies first), one reviewable commit per step.")
    else:
        lines.append(
            "No specific component was identified from the task: start by locating the code to change."
        )
    if strategy.migration_needed:
        lines.append("A public interface changes: expand it, migrate its callers, then remove the old form.")
    if any(s.kind == "missing_tests" and s.severity == "high" for s in smells):
        lines.append("There are no automated tests: write tests for the impacted behaviour first.")
    lines.append(f"Estimated complexity: {estimate.level} ({estimate.min_hours:g}-{estimate.max_hours:g} h).")
    decisions = [f"Implement in this order: {', '.join(s.title for s in strategy.sequence[:4])}"]
    if strategy.migration_needed:
        decisions.append("Use expand / migrate / contract for the public API")
    if analysis.cycles and impact and any(set(impact.modules) & set(c.members) for c in analysis.cycles):
        decisions.append("Change the members of the impacted dependency cycle together")
    return TechnicalDesign(proposal="\n".join(lines), decisions=decisions, method="template")


def facts_json(
    facts: ArchitectureFacts,
    analysis: DependencyAnalysis,
    impact: Impact | None,
    smells: list[Smell],
    strategy: Strategy,
    estimate: ComplexityEstimate,
) -> str:
    project = facts.project
    data = {
        "project": project.model_dump(include={"name", "type", "styles", "layers", "frameworks", "languages"})
        if project
        else None,
        "components": [c.model_dump() for c in analysis.components[:20]],
        "cycles": [c.model_dump() for c in analysis.cycles[:5]],
        "public_api": [a.module for a in analysis.public_api],
        "smells": [f"{s.kind} {s.location}: {'; '.join(s.evidence)}" for s in smells[:10]],
        "impact": impact.model_dump(include={"seeds", "components", "dependents"}) if impact else None,
        "knowledge": [p.citation for p in facts.knowledge[:6]],
        "previous_decisions": facts.previous_decisions,
        "sequence": [s.title for s in strategy.sequence],
        "risks": [r.description for r in strategy.risks],
        "estimate": estimate.model_dump(include={"level", "reasons"}),
    }
    return json.dumps(data, ensure_ascii=False, default=str)[:9000]
