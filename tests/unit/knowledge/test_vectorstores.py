"""The vector store contract, run identically on the memory store, real Chroma and real Qdrant (local
mode) in temporary folders (SC-004, constitution V)."""

import stat
from collections.abc import Callable
from pathlib import Path

import pytest

from app.providers.vectorstore import (
    MemoryVectorStore,
    MetadataFilter,
    VectorRecord,
    VectorStore,
    VectorStoreError,
)
from app.providers.vectorstore.chroma import ChromaVectorStore
from app.providers.vectorstore.qdrant import QdrantVectorStore

STORES: dict[str, Callable[[Path], VectorStore]] = {
    "memory": lambda _: MemoryVectorStore(),
    "chroma": lambda tmp: ChromaVectorStore(tmp / "chroma"),
    "qdrant": lambda tmp: QdrantVectorStore(tmp / "qdrant"),
}


@pytest.fixture(params=sorted(STORES))
def store(request: pytest.FixtureRequest, tmp_path: Path) -> VectorStore:
    return STORES[request.param](tmp_path)


def record(id: str, vector: list[float], text: str, **metadata: str | int) -> VectorRecord:
    return VectorRecord(
        id, vector, text, {"path": "a.md", "kind": "documentation", "document_hash": "h1", **metadata}
    )


RECORDS = [
    record(
        "r1",
        [1.0, 0.0, 0.0],
        "The ToolRegistry stores every tool by name",
        path="app/tools/registry.py",
        kind="source",
    ),
    record(
        "r2", [0.9, 0.1, 0.0], "Tools are registered by the composition root", path="README.md", kind="readme"
    ),
    record("r3", [0.0, 1.0, 0.0], "Git operations are validated", path="app/git/service.py", kind="source"),
    record("r4", [0.0, 0.0, 1.0], "Changelog: version 1.0", path="CHANGELOG.md", kind="changelog"),
]


async def filled(store: VectorStore) -> VectorStore:
    await store.ensure("kb_test", 3)
    await store.upsert("kb_test", RECORDS)
    return store


async def test_semantic_search_ranks_by_cosine_similarity(store: VectorStore) -> None:
    await filled(store)
    hits = await store.search("kb_test", [1.0, 0.05, 0.0], k=3)
    assert [h.id for h in hits] == ["r1", "r2", "r3"]
    assert hits[0].score > hits[1].score > hits[2].score and hits[0].score == pytest.approx(0.9988, abs=1e-3)
    assert hits[0].text.startswith("The ToolRegistry") and hits[0].metadata["kind"] == "source"


async def test_metadata_filters(store: VectorStore) -> None:
    await filled(store)
    only_source = await store.search("kb_test", [1.0, 0.0, 0.0], 5, MetadataFilter(equals={"kind": "source"}))
    assert {h.id for h in only_source} == {"r1", "r3"}
    any_of = await store.search(
        "kb_test", [1.0, 0.0, 0.0], 5, MetadataFilter(any_of={"kind": ["readme", "changelog"]})
    )
    assert {h.id for h in any_of} == {"r2", "r4"}
    prefix = await store.search("kb_test", [1.0, 0.0, 0.0], 5, MetadataFilter(prefix=("path", "app/")))
    assert {h.id for h in prefix} == {"r1", "r3"}


async def test_keyword_search_is_case_insensitive_and_scored_the_same_everywhere(store: VectorStore) -> None:
    await filled(store)
    hits = await store.keyword_search("kb_test", ["toolregistry", "name"], k=5)
    assert [h.id for h in hits] == ["r1"] and hits[0].score == pytest.approx(1.02)
    filtered = await store.keyword_search("kb_test", ["tools"], 5, MetadataFilter(equals={"kind": "readme"}))
    assert [h.id for h in filtered] == ["r2"]
    assert await store.keyword_search("kb_test", [], 5) == []


async def test_bookkeeping_for_incremental_indexing(store: VectorStore) -> None:
    await filled(store)
    assert await store.values("kb_test", "path", "document_hash") == {
        "app/tools/registry.py": "h1",
        "README.md": "h1",
        "app/git/service.py": "h1",
        "CHANGELOG.md": "h1",
    }
    assert await store.ids_where("kb_test", "path", "README.md") == {"r2"}
    assert await store.existing("kb_test", ["r1", "nope"]) == {"r1"}
    await store.set_metadata("kb_test", ["r2"], {"document_hash": "h2"})
    assert (await store.values("kb_test", "path", "document_hash"))["README.md"] == "h2"
    assert (await store.search("kb_test", [0.9, 0.1, 0.0], 1))[0].id == "r2"  # vector kept
    await store.delete("kb_test", ["r1", "r2"])
    assert await store.count("kb_test") == 2


async def test_upsert_replaces_and_drop_removes(store: VectorStore) -> None:
    await filled(store)
    await store.upsert(
        "kb_test",
        [record("r3", [0.0, 1.0, 0.0], "Git operations are checked first", path="app/git/service.py")],
    )
    assert await store.count("kb_test") == 4
    assert (await store.search("kb_test", [0.0, 1.0, 0.0], 1))[0].text == "Git operations are checked first"
    await store.drop("kb_test")
    assert not await store.exists("kb_test") and await store.count("kb_test") == 0
    await store.drop("kb_test")  # no error when absent


async def test_dimension_mismatch_is_refused(store: VectorStore) -> None:
    await store.ensure("kb_test", 3)
    await store.ensure("kb_test", 3)
    with pytest.raises(VectorStoreError, match="dimension"):
        await store.ensure("kb_test", 5)


async def test_empty_collection_searches(store: VectorStore) -> None:
    await store.ensure("kb_test", 3)
    assert await store.search("kb_test", [1.0, 0.0, 0.0], 3) == []
    assert await store.keyword_search("kb_test", ["tool"], 3) == []


@pytest.mark.parametrize("name", ["chroma", "qdrant"])
def test_index_folder_is_private(tmp_path: Path, name: str) -> None:
    STORES[name](tmp_path)
    mode = (tmp_path / name).stat().st_mode
    assert stat.S_IMODE(mode) == 0o700  # SEC-002: the index holds copies of project text


@pytest.mark.parametrize("name", ["chroma", "qdrant"])
async def test_the_index_persists_across_clients(tmp_path: Path, name: str) -> None:
    first = STORES[name](tmp_path)
    await filled(first)
    del first
    import gc

    gc.collect()
    second = STORES[name](tmp_path)
    assert await second.count("kb_test") == 4
