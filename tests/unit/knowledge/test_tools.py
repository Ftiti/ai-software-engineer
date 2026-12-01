"""Knowledge tools through the tool system; the same scenario on Chroma and Qdrant (AC, US4)."""

from pathlib import Path

import pytest

from app.capabilities.knowledge import build_knowledge_capability
from app.container import build_capabilities, build_local_tools
from app.knowledge import KnowledgeEngine
from app.providers.vectorstore import create_vector_store, lazy_vector_store
from app.providers.vectorstore.chroma import ChromaVectorStore
from app.providers.vectorstore.qdrant import QdrantVectorStore
from app.tools import ToolManager, ToolRegistry, ToolRequest
from app.tools.adapters import LocalToolAdapter
from tests.conftest import make_settings
from tests.unit.knowledge.conftest import MakeEngine

TOOL_NAMES = ["index_project", "rebuild_index", "retrieve_context", "search_knowledge"]


def manager(engine: KnowledgeEngine) -> ToolManager:
    return ToolManager(ToolRegistry(LocalToolAdapter(t) for t in build_knowledge_capability(engine).tools))


def call(name: str, **arguments: object) -> ToolRequest:
    return ToolRequest(tool_name=name, arguments=arguments, call_id=name)


def test_registered_without_opening_any_index(tmp_path: Path) -> None:
    settings = make_settings(fs_workspace_root=tmp_path, knowledge_index_dir=tmp_path / "index")
    names = [t.name for t in build_local_tools(settings)]
    assert set(TOOL_NAMES) <= set(names) and len(names) == len(set(names))
    knowledge = next(c for c in build_capabilities(settings) if c.name == "knowledge")
    assert sorted(t.name for t in knowledge.tools) == TOOL_NAMES and "retrieve_context" in knowledge.prompt
    assert not (tmp_path / "index").exists()  # the store is created on first use only
    planning = next(c for c in build_capabilities(settings) if c.name == "planning")
    assert planning.tools  # the planner sees "knowledge" among the available capabilities


def test_disabled_knowledge_registers_nothing(tmp_path: Path) -> None:
    settings = make_settings(fs_workspace_root=tmp_path, knowledge_enabled=False)
    assert not set(TOOL_NAMES) & {t.name for t in build_local_tools(settings)}


@pytest.mark.parametrize("store_name", ["chroma", "qdrant"])
async def test_same_scenario_on_every_vector_store(
    make_engine: MakeEngine, tmp_path: Path, store_name: str
) -> None:
    store = ChromaVectorStore(tmp_path / "c") if store_name == "chroma" else QdrantVectorStore(tmp_path / "q")
    tools = manager(make_engine(store))

    report = (await tools.execute(call("index_project"))).output
    assert (
        report["complete"] and report["indexed"] == 10 and report["skipped"][0]["path"] == "docs/manual.pdf"
    )
    found = (await tools.execute(call("search_knowledge", query="PaymentGateway refund", k=3))).output
    assert found["results"][0]["path"] == "shop/payments.py"
    filtered = (await tools.execute(call("search_knowledge", query="orders", kinds=["api"]))).output
    assert {r["path"] for r in filtered["results"]} == {"docs/api.md"}
    context = (await tools.execute(call("retrieve_context", query="JWT token", max_chars=800))).output
    assert context["characters"] <= 800 and context["citations"]
    again = (await tools.execute(call("index_project"))).output
    assert again["embeddings_computed"] == 0 and again["unchanged"] == 10
    rebuilt = (await tools.execute(call("rebuild_index"))).output
    assert rebuilt["indexed"] == 10 and rebuilt["unchanged"] == 0


@pytest.mark.parametrize(
    ("name", "arguments", "error"),
    [
        ("search_knowledge", {"query": "cart"}, "call index_project first"),
        ("search_knowledge", {"query": "  "}, "The query is empty"),
        ("index_project", {"path": "../"}, "outside the workspace"),
        ("retrieve_context", {"query": "cart", "max_chars": 10}, "Invalid arguments"),
        ("search_knowledge", {"query": "cart", "mode": "telepathy"}, "Invalid arguments"),
    ],
)
async def test_errors_are_readable(
    engine: KnowledgeEngine, name: str, arguments: dict[str, object], error: str
) -> None:
    result = await manager(engine).execute(call(name, **arguments))
    assert not result.ok and error in (result.error or "")


async def test_missing_vector_store_library_is_explained(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import builtins

    real_import = builtins.__import__

    def without_chroma(name: str, *args: object, **kwargs: object) -> object:
        if name == "chromadb":
            raise ImportError("No module named 'chromadb'")
        return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", without_chroma)
    store = lazy_vector_store(make_settings(knowledge_index_dir=tmp_path))
    from app.providers.vectorstore import VectorStoreError

    with pytest.raises(VectorStoreError, match="uv sync --extra chroma"):
        await store.exists("kb_x")
    with pytest.raises(VectorStoreError, match="Unknown vector store 'nope'"):
        create_vector_store(make_settings(knowledge_vector_store="nope"))
