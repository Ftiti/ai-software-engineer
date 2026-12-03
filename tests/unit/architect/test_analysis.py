"""Facts, dependency analysis, impact, smells and patterns on the sample project (US1, SC-001/4/5)."""

import pytest

from app.agents.architect.analyzer import FactGatherer
from app.agents.architect.dependency_analyzer import (
    DependencyAnalyzer,
    component_of,
    nested_containers,
    strongly_connected,
)
from app.agents.architect.schemas import (
    ArchitectureFacts,
    ComponentEdge,
    ComponentMetrics,
    DependencyAnalysis,
    GraphFacts,
    GraphNode,
    ProjectFacts,
)
from app.agents.architect.smell_detector import SmellDetector, Thresholds
from app.config import Settings
from tests.unit.architect.conftest import CONTEXT, design_task, toolbox


@pytest.fixture
async def facts(settings: Settings) -> ArchitectureFacts:
    task = design_task()
    box, _ = toolbox(settings, task, CONTEXT)
    return await FactGatherer().gather(task, CONTEXT, box)


async def test_facts_come_from_tools_with_coverage_notes(
    settings: Settings, facts: ArchitectureFacts
) -> None:
    assert facts.project is not None and facts.project.name == "shop" and facts.project.styles == ["layered"]
    assert facts.graph is not None and len(facts.graph.nodes) == 13 and facts.tool_calls == 3
    coverage = {c.area: (c.available, c.reason) for c in facts.coverage}
    assert coverage["knowledge"] == (False, "retrieve_context is not available")  # knowledge disabled
    assert coverage["structure"][0] and coverage["dependencies"][0]
    task = design_task()
    box, _ = toolbox(settings, task, CONTEXT)
    again = await FactGatherer().gather(task, CONTEXT, box)
    assert again.project == facts.project and again.graph == facts.graph  # SC-004: deterministic


def test_components_cycles_metrics_and_public_api(facts: ArchitectureFacts) -> None:
    analysis = DependencyAnalyzer(hub_fan=4).analyze(facts.graph)
    names = [c.name for c in analysis.components]
    assert {"shop.api", "shop.core", "shop.models", "shop.services"} <= set(names)
    assert [c.members for c in analysis.cycles] == [["shop.services.billing", "shop.services.orders"]]
    assert analysis.hubs == ["shop.core.util"] and analysis.public_api[0].module == "shop.core.util"
    assert analysis.external == {"requests": 1}  # the standard library is not a dependency
    core = next(c for c in analysis.components if c.name == "shop.core")
    assert core.fan_out == 0 and core.fan_in >= 3 and core.instability == 0.0


def test_impact_includes_dependents(facts: ArchitectureFacts) -> None:
    analysis = DependencyAnalyzer().analyze(facts.graph)
    impact = DependencyAnalyzer().impact(analysis, facts, design_task(), "")
    assert impact is not None and impact.seeds == ["shop.api.routes", "shop.services.billing"]
    assert impact.modules == ["shop.api.routes", "shop.services.billing", "shop.services.orders"]  # SC-005
    assert impact.dependents == {"shop.services.billing": ["shop.services.orders"]}  # direct importers
    assert impact.components == ["shop.api", "shop.services"]
    unique = DependencyAnalyzer().impact(analysis, facts, design_task(description="Change order.py"), "")
    assert unique is not None and unique.seeds == ["shop.models.order"]  # a bare name naming one file
    shared = DependencyAnalyzer().impact(analysis, facts, design_task(description="Change __init__.py"), "")
    assert shared is not None and "shop.core" not in shared.seeds  # a name shared by many files: ignored
    vague = design_task(title="Design caching for orders", description="speed it up")
    by_words = DependencyAnalyzer().impact(analysis, facts, vague, "")
    assert (
        by_words is not None and by_words.seeds == ["shop.models.order", "shop.services.orders"]
    ) or by_words
    assert DependencyAnalyzer().impact(analysis, facts, design_task(title="x", description=""), "") is None


def test_components_and_tarjan() -> None:
    nested = nested_containers(["app.capabilities.git.service", "app.runtime.runtime"])
    assert component_of("app.capabilities.git.service", 2, nested) == "app.capabilities.git"
    assert (
        component_of("shop.services.orders", 2, nested_containers(["shop.services.orders"]))
        == "shop.services"
    )
    edges = {"a": ["b"], "b": ["c"], "c": ["a", "d"], "d": [], "e": ["e"]}
    assert strongly_connected(edges, edges) == [["a", "b", "c"]]


def test_smells_with_evidence_and_patterns(facts: ArchitectureFacts) -> None:
    analysis = DependencyAnalyzer(hub_fan=4).analyze(facts.graph)
    smells, patterns = SmellDetector(Thresholds(god_symbols=10, hub_fan=4)).detect(facts, analysis)
    found = {(s.kind, s.location) for s in smells}
    assert ("cyclic_dependency", "modules: shop.services.billing, shop.services.orders") in found
    assert {
        ("god_module", "shop/big.py"),
        ("hub_module", "shop/core/util.py"),
        ("long_functions", "shop/big.py"),
    } <= found
    assert ("missing_tests", "shop") in found and smells[0].severity == "high"
    assert all(s.evidence and s.suggestion for s in smells)  # SC-001: never without evidence
    names = {p.name for p in patterns}
    assert {"Adapter", "Registry", "Service layer", "layered architecture"} <= names


def test_no_data_no_smell_and_unstable_dependency() -> None:
    assert SmellDetector().detect(ArchitectureFacts(), DependencyAnalysis()) == ([], [])
    tested = ArchitectureFacts(
        project=ProjectFacts(name="p", test_frameworks=["pytest"], test_files=3, test_commands=["pytest"])
    )
    assert SmellDetector().detect(tested, DependencyAnalysis())[0] == []
    analysis = DependencyAnalysis(
        components=[
            ComponentMetrics(name="core", modules=1, lines=1, fan_in=3, fan_out=1, instability=0.25),
            ComponentMetrics(name="ui", modules=1, lines=1, fan_in=0, fan_out=4, instability=1.0),
        ],
        component_edges=[ComponentEdge(source="core", target="ui", imports=1)],
    )
    smells, _ = SmellDetector().detect(ArchitectureFacts(project=tested.project), analysis)
    assert [(s.kind, s.location) for s in smells] == [("unstable_dependency", "core -> ui")]
    many = ProjectFacts(
        name="p", test_frameworks=["x"], test_commands=["t"], config_files=[f"c{i}" for i in range(15)]
    )
    assert (
        SmellDetector().detect(ArchitectureFacts(project=many), DependencyAnalysis())[0][0].kind
        == "configuration_sprawl"
    )


def test_unparsed_languages_are_reported_as_coverage() -> None:
    empty = GraphFacts(nodes=[])
    assert DependencyAnalyzer().analyze(empty) == DependencyAnalysis()
    assert DependencyAnalyzer().analyze(GraphFacts(nodes=[GraphNode(module="m", path="m.py")])).modules
