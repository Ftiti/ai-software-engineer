"""Estimate, strategy and the design proposal (US2, SC-002)."""

import asyncio
from typing import Any

import pytest
from langchain_core.messages import AIMessage, BaseMessage

from app.agents.architect.analyzer import FactGatherer
from app.agents.architect.dependency_analyzer import DependencyAnalyzer
from app.agents.architect.designer import Designer
from app.agents.architect.estimator import ComplexityEstimator
from app.agents.architect.schemas import ArchitectureFacts, CoverageNote, DependencyAnalysis
from app.agents.architect.smell_detector import SmellDetector, Thresholds
from app.agents.architect.strategist import Strategist, dependency_order
from app.config import Settings
from tests.conftest import FakeProvider
from tests.unit.architect.conftest import CONTEXT, design_task, toolbox
from tests.unit.runtime.conftest import ScriptedToolModel


@pytest.fixture
async def pipeline(settings: Settings) -> dict[str, Any]:
    task = design_task()
    box, _ = toolbox(settings, task, CONTEXT)
    facts = await FactGatherer().gather(task, CONTEXT, box)
    analysis = DependencyAnalyzer(hub_fan=4).analyze(facts.graph)
    impact = DependencyAnalyzer().impact(analysis, facts, task, "")
    smells, _ = SmellDetector(Thresholds(god_symbols=10, hub_fan=4)).detect(facts, analysis)
    estimate = ComplexityEstimator().estimate(facts, analysis, impact, smells, task)
    strategy = Strategist().plan(task, facts, analysis, impact, smells)
    return locals()


def test_estimate_has_reasons_and_confidence(pipeline: dict[str, Any]) -> None:
    estimate = pipeline["estimate"]
    assert estimate.level == "medium" and (estimate.min_hours, estimate.max_hours) == (4, 16)
    assert any("dependency cycle" in r for r in estimate.reasons) and any(
        "no automated tests" in r for r in estimate.reasons
    )
    assert estimate.confidence == 0.7  # knowledge was not available
    blind = ArchitectureFacts(coverage=[CoverageNote(area=a, available=False) for a in ("x", "y", "z", "w")])
    low = ComplexityEstimator().estimate(blind, DependencyAnalysis(), None, [], design_task(kind="analyze"))
    assert low.level == "low" and low.confidence == 0.3


def test_strategy_order_rollback_risks_criteria(pipeline: dict[str, Any]) -> None:
    strategy = pipeline["strategy"]
    titles = [s.title for s in strategy.sequence]
    assert titles[0] == "Add tests around the impacted area first"  # no tests in the project
    assert titles.index("Change shop.services") < titles.index("Change shop.api")  # dependencies first
    assert titles[-1] == "Verify" and not strategy.migration_needed
    assert any("git revert" in r for r in strategy.rollback)
    assert any("dependency cycle" in r.description for r in strategy.risks)
    assert "No new dependency cycle between modules or components" in strategy.acceptance_criteria


def test_migration_when_a_public_api_changes(pipeline: dict[str, Any]) -> None:
    task = design_task(description="Change shop/core/util.py logging", kind="migrate")
    facts, analysis, smells = pipeline["facts"], pipeline["analysis"], pipeline["smells"]
    impact = DependencyAnalyzer().impact(analysis, facts, task, "")
    strategy = Strategist().plan(task, facts, analysis, impact, smells)
    assert strategy.migration_needed and [s.title.split(":")[0] for s in strategy.migration] == [
        "Expand",
        "Migrate the callers",
        "Contract",
    ]
    assert "shop.api.routes" in strategy.migration[1].details
    assert any("Back up" in r for r in strategy.rollback) and any(
        "Public API" in r.description for r in strategy.risks
    )


def test_cycles_stay_together_in_the_order(pipeline: dict[str, Any]) -> None:
    analysis = pipeline["analysis"].model_copy(
        update={
            "component_edges": [
                *pipeline["analysis"].component_edges,
                type(pipeline["analysis"].component_edges[0])(
                    source="shop.core", target="shop.api", imports=1
                ),
            ]
        }
    )
    groups = dependency_order(["shop.api", "shop.core", "shop.services"], analysis)
    assert ["shop.api", "shop.core", "shop.services"] in groups or any(len(g) > 1 for g in groups)


def llm(reply: Any) -> FakeProvider:
    def script(messages: list[BaseMessage]) -> AIMessage:
        if isinstance(reply, Exception):
            raise reply
        return AIMessage(content=reply)

    return FakeProvider(ScriptedToolModel(script=script))


async def design(pipeline: dict[str, Any], provider: Any, timeout: float = 5) -> Any:
    p = pipeline
    return await Designer(provider, timeout=timeout).design(
        p["task"],
        "design refunds",
        p["facts"],
        p["analysis"],
        p["impact"],
        p["smells"],
        p["strategy"],
        p["estimate"],
    )


async def test_the_llm_writes_the_proposal_from_the_facts(pipeline: dict[str, Any]) -> None:
    good = await design(
        pipeline,
        llm(
            '{"proposal": "Add a RefundService in shop.services", "decisions": ["Keep billing'
            ' stateless"], "alternatives": ["A separate refunds package: too early"]}'
        ),
    )
    assert good.method == "llm" and good.proposal.startswith("Add a RefundService")
    assert good.decisions == ["Keep billing stateless"] and good.alternatives and not good.warnings
    text = await design(pipeline, llm("Just add a refund function."))
    assert (
        text.method == "llm" and text.proposal == "Just add a refund function." and "JSON" in text.warnings[0]
    )


@pytest.mark.parametrize("failure", [ConnectionError("ollama is down"), ""])
async def test_template_when_the_llm_fails(pipeline: dict[str, Any], failure: Any) -> None:
    fallback = await design(pipeline, llm(failure))
    assert fallback.method == "template" and fallback.warnings  # SC-002: the design is always there
    assert "shop.api, shop.services" in fallback.proposal and fallback.decisions


async def test_template_when_the_llm_is_slow(pipeline: dict[str, Any]) -> None:
    class Slow(ScriptedToolModel):
        async def _agenerate(self, *args: Any, **kwargs: Any) -> Any:
            await asyncio.sleep(5)

    slow = await design(pipeline, FakeProvider(Slow(script=None)), timeout=0.05)
    assert slow.method == "template" and "did not answer within" in slow.warnings[0]
    assert (await design(pipeline, None)).method == "template"
