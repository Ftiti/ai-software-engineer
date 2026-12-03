"""The Architect agent: analyses the project and designs the change. It never modifies the project.

::

    facts (read-only tools) ─► dependency analysis ─► impact ─► smells + patterns ─► estimate
          ─► strategy (sequence, migration, rollback, risks, criteria) ─► proposal (LLM, template fallback)
          ─► report (Markdown, saved outside the project, decisions remembered)

Everything but the proposal is deterministic: the same project gives the same facts.
"""

import asyncio

from app.agents.architect.analyzer import FactGatherer
from app.agents.architect.dependency_analyzer import DependencyAnalyzer
from app.agents.architect.designer import Designer
from app.agents.architect.estimator import ComplexityEstimator
from app.agents.architect.reporter import ArchitectureReporter
from app.agents.architect.schemas import ArchitectureReport
from app.agents.architect.smell_detector import SmellDetector, Thresholds
from app.agents.architect.strategist import Strategist
from app.agents.base.specialist import AgentProfile, AgentResult, AgentToolbox, Assignment, is_transient
from app.providers.llm import LLMProvider
from app.runtime import ExecutionContext, ToolInvoker

DESIGN_KINDS = frozenset({"design", "implement", "fix", "migrate", "configure"})
REPORT_SECONDS = 5.0  # kept from the deadline for saving the report


class ArchitectAgent:
    def __init__(
        self,
        profile: AgentProfile,
        llm: LLMProvider | None,
        *,
        thresholds: Thresholds | None = None,
        max_modules: int = 2000,
        llm_timeout: float = 90.0,
        remember: bool = True,
    ) -> None:
        self.profile = profile
        self._gatherer = FactGatherer(max_modules=max_modules)
        self._dependencies = DependencyAnalyzer(hub_fan=(thresholds or Thresholds()).hub_fan)
        self._smells = SmellDetector(thresholds)
        self._estimator = ComplexityEstimator()
        self._strategist = Strategist()
        self._designer = Designer(llm, timeout=llm_timeout, model=profile.model)
        self._reporter = ArchitectureReporter(remember=remember)

    async def run(self, assignment: Assignment, context: ExecutionContext, tools: ToolInvoker) -> AgentResult:
        started = asyncio.get_running_loop().time()
        task = assignment.task
        toolbox = AgentToolbox(tools, may_modify=False)  # the Architect only reads, whatever the task says
        facts = await self._gatherer.gather(task, context, toolbox)
        if facts.project is None and facts.graph is None:
            reasons = "; ".join(f"{c.area}: {c.reason}" for c in facts.coverage if not c.available)
            error = f"No architecture fact could be gathered ({reasons or 'no tool available'})"
            return AgentResult(
                ok=False, error=error, transient=is_transient(reasons), tool_calls=toolbox.calls
            )
        analysis = self._dependencies.analyze(facts.graph)
        impact = self._dependencies.impact(analysis, facts, task, context.request)
        smells, patterns = self._smells.detect(facts, analysis)
        estimate = self._estimator.estimate(facts, analysis, impact, smells, task)
        strategy = design = None
        if task.kind in DESIGN_KINDS or impact is not None:
            strategy = self._strategist.plan(task, facts, analysis, impact, smells)
            remaining = assignment.deadline - (asyncio.get_running_loop().time() - started) - REPORT_SECONDS
            design = await self._designer.design(
                task,
                context.request,
                facts,
                analysis,
                impact,
                smells,
                strategy,
                estimate,
                timeout=max(1.0, remaining),
            )
        report = ArchitectureReport(
            title=f"{'Technical design' if design else 'Architecture report'}: {task.title}",
            objective=context.request,
            task_id=task.id,
            facts=facts,
            analysis=analysis,
            smells=smells,
            patterns=patterns,
            impact=impact,
            estimate=estimate,
            strategy=strategy,
            design=design,
        )
        report, _ = await self._reporter.publish(report, context, toolbox)
        notes = [f"{c.area} not analysed: {c.reason}" for c in facts.coverage if not c.available]
        if design:
            notes += design.warnings
        return AgentResult(
            ok=True,
            summary=self._reporter.summary(report),
            tool_calls=toolbox.calls,
            changes=[],  # never writes the project (documents live outside it)
            notes=notes,
        )
