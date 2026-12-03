"""The Architect end to end: report, saved document, memories, under the Supervisor and the Runtime;
the project never changes (US3, US4, SC-003)."""

from pathlib import Path

from langchain_core.messages import AIMessage, BaseMessage

from app.agents.architect import PROFILE, ArchitectAgent, build_agent
from app.agents.architect.smell_detector import Thresholds
from app.agents.base.discovery import AgentBuildContext, discover_definitions
from app.agents.base.specialist import Assignment
from app.agents.supervisor import AgentRegistry, PlanReviewed
from app.config import Settings
from app.container import build_components
from app.runtime import (
    AgentRuntime,
    AuthorizationPolicy,
    Dispatcher,
    EventBus,
    HookPoint,
    MiddlewareChain,
    PlanStatus,
    RuntimeEvent,
    RuntimeState,
    WorkPlan,
    WorkTask,
)
from app.tools import ToolManager, ToolRegistry, ToolRequest
from app.tools.adapters import LocalToolAdapter
from tests.conftest import FakeProvider
from tests.unit.agents.conftest import supervisor
from tests.unit.architect.conftest import CONTEXT, catalog, design_task, snapshot, toolbox
from tests.unit.runtime.conftest import FakePlanSource, ScriptedToolModel

PROPOSAL = (
    '{"proposal": "Add a RefundService next to billing.", "decisions": ["Refunds live in shop.services"]}'
)


def llm() -> FakeProvider:
    def script(messages: list[BaseMessage]) -> AIMessage:
        return AIMessage(content=PROPOSAL)

    return FakeProvider(ScriptedToolModel(script=script))


def architect() -> ArchitectAgent:
    return ArchitectAgent(PROFILE, llm(), thresholds=Thresholds(god_symbols=10, hub_fan=4))


async def test_design_report_saved_remembered_and_project_untouched(
    settings: Settings, workspace: Path
) -> None:
    before = snapshot(workspace)
    task = design_task()
    box, calls = toolbox(settings, task, CONTEXT)
    result = await architect().run(Assignment(task=task, agent="architect", deadline=60), CONTEXT, box)
    assert result.ok and result.changes == []
    assert snapshot(workspace) == before  # SC-003
    tools = [c.tool for c in calls]
    assert tools[:3] == ["analyze_project", "dependency_graph", "recall"] and "save_document" in tools
    assert tools.count("remember") >= 2 and all(c.ok for c in calls)
    location = Path(
        next(c.output for c in calls if c.tool == "save_document").split('"location": "')[1].split('"')[0]
    )
    document = location.read_text()
    for section in (
        "## Architecture report",
        "## Dependency analysis",
        "## Patterns and smells",
        "## Impacted components",
        "### Architecture proposal",
        "### Implementation sequence",
        "### Rollback strategy",
        "### Risk analysis",
        "### Acceptance criteria",
        "## Complexity",
        "## Coverage",
    ):
        assert section in document, section
    assert "Add a RefundService" in document and "cyclic_dependency" in document
    assert f"Full report: {location}" in result.summary and "Complexity: medium" in result.summary
    assert "knowledge not analysed" in " ".join(result.notes)
    recalled = await ToolManager(
        ToolRegistry(LocalToolAdapter(t) for c in build_components(settings).capabilities for t in c.tools)
    ).execute(ToolRequest(tool_name="recall", arguments={"query": "refunds billing", "types": ["project"]}))
    assert any("Refunds live in shop.services" in h["item"]["content"] for h in recalled.output["hits"])


async def test_a_bare_analysis_has_no_design(settings: Settings) -> None:
    task = design_task(title="Analyse the architecture", description="", kind="analyze")
    box, _ = toolbox(settings, task, CONTEXT)
    result = await architect().run(Assignment(task=task, agent="architect", deadline=60), CONTEXT, box)
    assert result.ok and result.summary.startswith("Architecture report: Analyse the architecture.")
    assert "Sequence:" not in result.summary and "components" in result.summary


async def test_no_tools_no_facts(settings: Settings) -> None:
    task = design_task(capabilities=[])
    box, _ = toolbox(settings, task, CONTEXT)
    result = await architect().run(Assignment(task=task, agent="architect", deadline=60), CONTEXT, box)
    assert not result.ok and "No architecture fact could be gathered" in (result.error or "")


def test_the_package_provides_its_own_factory(settings: Settings) -> None:
    definition = next(d for d in discover_definitions() if d.profile.name == "architect")
    assert definition.factory is build_agent and "documents" in definition.profile.capabilities
    agent = build_agent(AgentBuildContext(PROFILE, definition.prompt, llm(), settings))
    assert isinstance(agent, ArchitectAgent) and agent.profile.name == "architect"


async def test_under_the_supervisor_and_the_runtime(settings: Settings, workspace: Path) -> None:
    before = snapshot(workspace)
    bus, seen = EventBus(), []

    async def keep(event: RuntimeEvent) -> None:
        seen.append(event)

    bus.subscribe(RuntimeEvent, keep)
    plan = WorkPlan(
        plan_id="p",
        status=PlanStatus.READY,
        goal="design refunds",
        tasks=[
            WorkTask(
                id="T01",
                title="Analyse the billing flow",
                description="shop/services/billing.py",
                kind="analyze",
                capabilities=["project"],
                modifies=False,
                requires_approval=False,
            ),
            WorkTask(
                id="T02",
                title="Design refunds",
                description="Add refunds to shop/services/billing.py",
                kind="design",
                depends_on=["T01"],
                modifies=False,
                requires_approval=False,
            ),
        ],
    )
    sup = supervisor([], bus=bus)
    sup.registry = AgentRegistry([architect()], bus=bus)
    sup.coordinator._registry = sup.registry
    tools = ToolManager(
        ToolRegistry(LocalToolAdapter(t) for c in build_components(settings).capabilities for t in c.tools)
    )
    dispatcher = Dispatcher(
        FakePlanSource(plan),
        tools,
        handlers=[sup],
        middleware=MiddlewareChain(),
        catalog=catalog(settings),
        policy=AuthorizationPolicy(),
    )
    runtime = AgentRuntime(dispatcher, response_writer=sup.reporter, bus=bus)
    runtime.hooks.register(HookPoint.AFTER_PLANNING, sup.review_plan)
    result = await runtime.submit("design refunds for the shop")
    assert result.state is RuntimeState.COMPLETED, result
    assert next(e for e in seen if isinstance(e, PlanReviewed)).assignments == {
        "T01": "architect",
        "T02": "architect",
    }
    assert "| T02 Design refunds | architect | succeeded | 1 |" in result.response
    record = await runtime.get(result.execution_id)
    design_tools = [c.tool for c in record.context.tool_results if c.task_id == "T02"]
    assert (
        "dependency_graph" in design_tools and "save_document" in design_tools
    )  # equipped by the Supervisor
    assert all(c.ok for c in record.context.tool_results)
    assert snapshot(workspace) == before
