"""The project-wide module graph from the Code Intelligence index, in one call (R2)."""

from app.config import Settings
from app.tools import ToolRequest
from tests.unit.architect.conftest import tool_manager


async def test_dependency_graph(settings: Settings) -> None:
    result = await tool_manager(settings).execute(ToolRequest(tool_name="dependency_graph", arguments={}))
    assert result.ok, result.error
    graph = result.output
    nodes = {n["module"]: n for n in graph["nodes"]}
    assert "shop.services.orders" in nodes and nodes["shop.services.orders"]["class_names"] == [
        "OrderService"
    ]
    assert nodes["shop.big"]["long_functions"] == 3 and nodes["shop.big"]["functions"] == 15
    edges = {(e["source"], e["target"]) for e in graph["edges"]}
    assert ("shop.services.orders", "shop.services.billing") in edges
    assert ("shop.services.billing", "shop.services.orders") in edges
    assert ("shop.api.routes", "shop.core.util") in edges
    assert graph["external"]["requests"] == 1 and graph["languages"] == {"python": len(nodes)}
    capped = await tool_manager(settings).execute(
        ToolRequest(tool_name="dependency_graph", arguments={"max_modules": 3})
    )
    assert capped.output["truncated"] and len(capped.output["nodes"]) == 3
