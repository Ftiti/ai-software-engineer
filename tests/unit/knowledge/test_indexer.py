"""Indexing: full, incremental, rebuild, time budget, skipped files, secrets, consistency (US1)."""

from pathlib import Path

import pytest

from app.knowledge import KnowledgeEngine
from app.knowledge.exceptions import EmbeddingError
from app.providers.vectorstore import MemoryVectorStore
from tests.unit.knowledge.conftest import MakeEngine
from tests.unit.knowledge.fakes import FakeEmbeddings

INDEXED = {
    "README.md",
    "docs/architecture.md",
    "docs/api.md",
    "CHANGELOG.md",
    "shop/__init__.py",
    "shop/payments.py",
    "shop/auth.py",
    "shop/cart.py",
    "tests/test_cart.py",
    "frontend/app.js",
    "pyproject.toml",
}


async def paths(engine: KnowledgeEngine, store: MemoryVectorStore) -> set[str]:
    collection = (await engine.status()).collection
    return set(await store.values(collection, "path", "path"))


async def test_full_index_report(make_engine: MakeEngine) -> None:
    store = MemoryVectorStore()
    engine = make_engine(store)
    report = await engine.index()
    assert report.complete and report.root == "."
    assert report.indexed == 10
    assert report.ignored == 3  # package-lock.json and logo.png (no loader), shop/__init__.py (empty)
    assert [(s.path, "PDF" in s.reason) for s in report.skipped] == [("docs/manual.pdf", True)]
    assert report.embeddings_computed == report.chunks_added > 10
    assert await paths(engine, store) == INDEXED - {"shop/__init__.py"}


async def test_secrets_are_never_indexed(make_engine: MakeEngine) -> None:
    store = MemoryVectorStore()
    engine = make_engine(store)
    await engine.index()
    collection = (await engine.status()).collection
    everything = " ".join(
        r.text for r in (await store.keyword_search(collection, ["STRIPE_KEY", "secret"], 50))
    )
    assert "SUPER_SECRET" not in everything and ".env" not in await paths(engine, store)


async def test_reindexing_an_unchanged_project_computes_no_embedding(make_engine: MakeEngine) -> None:
    engine = make_engine()
    first = await engine.index()
    again = await engine.index()
    assert again.embeddings_computed == 0 and again.indexed == 0  # SC-002
    assert again.unchanged == first.indexed


async def test_incremental_index_processes_only_changes(make_engine: MakeEngine, workspace: Path) -> None:
    store = MemoryVectorStore()
    engine = make_engine(store)
    await engine.index()
    readme = workspace / "README.md"
    readme.write_text(readme.read_text() + "\n## Support\n\nWrite to support@example.com.\n")
    (workspace / "docs/faq.md").write_text("# FAQ\n\nHow do I reset my password? Use the login page.\n")
    (workspace / "shop/auth.py").unlink()

    report = await engine.index()
    assert (report.indexed, report.removed) == (2, 1)
    assert report.chunks_reused > 0  # the README's unchanged sections kept their vectors
    assert report.embeddings_computed == report.chunks_added
    assert "shop/auth.py" not in await paths(engine, store) and "docs/faq.md" in await paths(engine, store)
    hits = await engine.search("support email", k=1)
    assert hits.results[0].path == "README.md" and hits.results[0].section == "Demo shop > Support"


async def test_rebuild_starts_from_scratch(make_engine: MakeEngine, embeddings: FakeEmbeddings) -> None:
    engine = make_engine()
    first = await engine.index()
    rebuilt = await engine.rebuild()
    assert rebuilt.unchanged == 0 and rebuilt.embeddings_computed == first.embeddings_computed


async def test_time_budget_makes_indexing_resumable(make_engine: MakeEngine, settings) -> None:  # type: ignore[no-untyped-def]
    engine = make_engine(settings_=settings.model_copy(update={"knowledge_index_budget": 1e-9}))
    partial = await engine.index()
    assert not partial.complete and partial.indexed < 10
    total = partial.indexed
    for _ in range(20):
        report = await engine.index()
        total += report.indexed
        if report.complete:
            break
    assert report.complete and total == 10


async def test_a_failing_embedding_stops_the_call_but_keeps_its_work(make_engine: MakeEngine) -> None:
    class Failing(FakeEmbeddings):
        async def embed_documents(self, texts):  # type: ignore[no-untyped-def, override]
            if any("Redis" in t for t in texts):
                from app.providers.embeddings import EmbeddingProviderError

                raise EmbeddingProviderError("ollama is down")
            return await super().embed_documents(texts)

    store = MemoryVectorStore()
    report = await make_engine(store, embeddings=Failing()).index()
    assert not report.complete and report.indexed > 0  # the documents before the failure are kept
    assert any("Stopped early" in w and "ollama is down" in w for w in report.warnings)
    engine = make_engine(store)
    assert "docs/architecture.md" not in await paths(engine, store)  # never half written
    resumed = await engine.index()  # the provider is back
    assert resumed.complete and resumed.unchanged == report.indexed
    assert "docs/architecture.md" in await paths(engine, store)


async def test_a_failure_before_any_progress_is_an_error(make_engine: MakeEngine) -> None:
    class Down(FakeEmbeddings):
        async def embed_documents(self, texts):  # type: ignore[no-untyped-def, override]
            from app.providers.embeddings import EmbeddingProviderError

            raise EmbeddingProviderError("connection refused")

    with pytest.raises(EmbeddingError, match="connection refused"):
        await make_engine(embeddings=Down()).index()


async def test_a_large_document_progresses_over_several_calls() -> None:
    """A document too big for one call is written batch by batch and finished by the next calls,
    without recomputing any embedding; it only counts as indexed once complete."""
    from app.knowledge import (
        Chunker,
        Indexer,
        KnowledgeEmbeddingService,
        SourceFile,
        SourceSnapshot,
        default_loaders,
    )

    now = [0.0]

    class Clocked(FakeEmbeddings):  # every embedded text "takes" one second
        async def embed_documents(self, texts):  # type: ignore[no-untyped-def, override]
            now[0] += len(texts)
            return await super().embed_documents(texts)

    big = "\n\n".join(f"Paragraph {i}. " + "word " * 250 for i in range(20))

    class Source:
        async def read(self, path: str) -> str:
            return big

    store = MemoryVectorStore()
    service = KnowledgeEmbeddingService(Clocked())
    indexer = Indexer(
        Source(),  # type: ignore[arg-type]
        default_loaders(),
        Chunker(),
        service,
        store,
        batch=8,
        clock=lambda: now[0],
    )
    snapshot = SourceSnapshot(".", "p" * 12, (SourceFile("big.md", len(big)),))
    reports = []
    for _ in range(5):
        reports.append(await indexer.index("kb_test", snapshot, budget=10))
        if reports[-1].complete:
            break
    # ~20 chunks at 1 s each, budget 10 s per call: 2 batches of 8 in the first call, the rest in the second
    assert [r.complete for r in reports] == [False, True]
    assert [r.chunks_added for r in reports] == [16, 4]
    assert [r.indexed for r in reports] == [0, 1]  # pending until the last batch is written
    assert any("partly indexed" in w for w in reports[0].warnings)
    assert service.computed == sum(r.chunks_added for r in reports) == await store.count("kb_test")
    assert (await indexer.index("kb_test", snapshot, budget=10)).unchanged == 1  # now complete


async def test_another_embedding_model_uses_another_collection(make_engine: MakeEngine) -> None:
    store = MemoryVectorStore()
    small = make_engine(store)
    large = make_engine(store, embeddings=FakeEmbeddings("bigger", dimension=512))
    await small.index()
    assert (await small.status()).collection != (await large.status()).collection
    from app.knowledge.exceptions import NotIndexed

    with pytest.raises(NotIndexed, match="call index_project first"):
        await large.search("payments")
    assert (await large.index()).indexed == 10


async def test_status(make_engine: MakeEngine) -> None:
    engine = make_engine()
    assert not (await engine.status()).indexed
    await engine.index()
    status = await engine.status()
    assert status.indexed and status.documents == 10 and status.chunks > 10
    assert status.embedding_model == "fake:bag-of-words" and status.vector_store == "memory"
