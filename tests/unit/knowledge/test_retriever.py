"""Retrieval: quality, modes, filters, top-k, ranking, context, errors (US2, US3)."""

import time

import pytest

from app.knowledge import KnowledgeEngine, SearchFilters, SearchMode
from app.knowledge.exceptions import InvalidQuery, NotIndexed
from app.knowledge.ranking import fuse, rank
from app.knowledge.retriever import excerpt, query_terms
from app.knowledge.schemas import DocumentKind
from app.providers.vectorstore import VectorHit
from tests.unit.knowledge.fakes import QUESTIONS


@pytest.fixture
async def indexed(engine: KnowledgeEngine) -> KnowledgeEngine:
    await engine.index()
    return engine


async def test_expected_sources_rank_first(indexed: KnowledgeEngine) -> None:
    """SC-001: the expected file is the first result for at least 90% of the questions."""
    misses = []
    for question, expected in QUESTIONS:
        top = (await indexed.search(question, k=3)).results[0]
        if top.path != expected:
            misses.append((question, top.path))
    assert len(misses) <= len(QUESTIONS) // 10, misses


async def test_results_are_explained_and_cited(indexed: KnowledgeEngine) -> None:
    result = (await indexed.search("PaymentGateway refund", k=1)).results[0]
    assert result.path == "shop/payments.py" and result.section == "PaymentGateway"
    assert (
        result.citation == f"shop/payments.py:{result.start_line}-{result.end_line}"
        and result.start_line == 6
    )
    assert result.semantic_score is not None and result.keyword_score is not None and 0 < result.score <= 1
    assert result.kind is DocumentKind.SOURCE and result.language == "Python"
    assert "refund" in result.excerpt.lower()


async def test_keyword_mode_finds_exact_identifiers(indexed: KnowledgeEngine) -> None:
    response = await indexed.search("renderProductList", mode=SearchMode.KEYWORD, k=5)
    assert [r.path for r in response.results] == ["frontend/app.js"]
    assert response.results[0].semantic_score is None


async def test_semantic_mode(indexed: KnowledgeEngine) -> None:
    response = await indexed.search("how do users log in", mode=SearchMode.SEMANTIC, k=3)
    assert response.results and all(r.keyword_score is None for r in response.results)


@pytest.mark.parametrize(
    ("filters", "allowed"),
    [
        (
            SearchFilters(kinds=[DocumentKind.ARCHITECTURE, DocumentKind.API]),
            {"docs/architecture.md", "docs/api.md"},
        ),
        (SearchFilters(languages=["JavaScript"]), {"frontend/app.js"}),
        (SearchFilters(path_prefix="shop"), {"shop/payments.py", "shop/auth.py", "shop/cart.py"}),
        (SearchFilters(kinds=[DocumentKind.TEST]), {"tests/test_cart.py"}),
        (SearchFilters(kinds=[DocumentKind.CHANGELOG, DocumentKind.README]), {"CHANGELOG.md", "README.md"}),
    ],
)
async def test_metadata_filters(indexed: KnowledgeEngine, filters: SearchFilters, allowed: set[str]) -> None:
    response = await indexed.search("payments tokens cart orders cache", k=20, filters=filters)
    assert response.results and {r.path for r in response.results} <= allowed


async def test_top_k_and_order(indexed: KnowledgeEngine) -> None:
    response = await indexed.search("cart", k=4)
    assert len(response.results) == 4 and [r.rank for r in response.results] == [1, 2, 3, 4]
    scores = [r.score for r in response.results]
    assert scores == sorted(scores, reverse=True)


async def test_context_block_is_cited_and_within_budget(indexed: KnowledgeEngine) -> None:
    block = await indexed.retrieve_context("JWT tokens login", k=5, max_chars=600)
    assert block.characters <= 600 and block.context.startswith("Project knowledge for: JWT tokens login")
    assert block.citations and block.context.count("[1] ") == 1 and block.citations[0] in block.context
    full = await indexed.retrieve_context("JWT tokens login", k=5, max_chars=20_000)
    assert not full.truncated and len(full.results) >= len(block.results)


async def test_invalid_queries(indexed: KnowledgeEngine) -> None:
    with pytest.raises(InvalidQuery, match="empty"):
        await indexed.search("   ")
    with pytest.raises(InvalidQuery, match="between 1 and 50"):
        await indexed.search("cart", k=500)
    with pytest.raises(InvalidQuery, match="at least 200"):
        await indexed.retrieve_context("cart", max_chars=10)


async def test_searching_before_indexing(engine: KnowledgeEngine) -> None:
    with pytest.raises(NotIndexed, match="call index_project first"):
        await engine.search("cart")


async def test_search_is_fast_and_cached(indexed: KnowledgeEngine) -> None:
    start = time.perf_counter()
    first = await indexed.search("Redis cache invalidation", k=5)
    assert time.perf_counter() - start < 1.0  # NFR-005 (fake embeddings: no model latency)
    assert await indexed.search("Redis cache invalidation", k=5) is first  # cached until the index changes


def test_query_terms_keep_identifiers() -> None:
    assert query_terms("How does the ToolRegistry register tool_manager.execute?") == [
        "ToolRegistry",
        "register",
        "tool_manager.execute",
    ]


def test_fusion_and_ranking() -> None:
    a = VectorHit("a", "alpha text", {"path": "a.md", "kind": "readme"}, 0.9)
    b = VectorHit("b", "beta text", {"path": "b.py", "kind": "source"}, 0.8)
    copy = VectorHit("c", "alpha   text", {"path": "c.md", "kind": "readme"}, 0.7)  # same text as a
    fused = fuse([a, b, copy], [b], SearchMode.HYBRID)
    ranked = rank(fused, 5)
    assert [r.hit.id for r in ranked] == ["b", "a"]  # b is in both lists; c duplicates a
    assert ranked[0].score == pytest.approx(0.9919) and ranked[0].keyword_rank == 1  # 2nd + 1st of 2 lists
    assert ranked[1].keyword_rank is None
    weighted = rank(fused, 5, weights={"readme": 3.0})
    assert weighted[0].hit.id == "a"
    assert [r.hit.id for r in rank(fused, 5, min_score=0.9)] == ["b"]


def test_excerpt_starts_near_the_terms() -> None:
    text = "x " * 200 + "the refund happens here " + "y " * 200
    snippet = excerpt(text, ["refund"])
    assert snippet.startswith("…") and "refund" in snippet and len(snippet) <= 302
