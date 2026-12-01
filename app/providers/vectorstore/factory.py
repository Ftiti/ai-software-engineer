"""Chooses the vector store from the settings. Register new stores with :func:`register_store`."""

from collections.abc import Callable, Sequence

from app.config import Settings
from app.providers.vectorstore.base import (
    Metadata,
    MetadataFilter,
    MetadataValue,
    VectorHit,
    VectorRecord,
    VectorStore,
    VectorStoreError,
)
from app.providers.vectorstore.memory import MemoryVectorStore

StoreBuilder = Callable[[Settings], VectorStore]


def _chroma(settings: Settings) -> VectorStore:
    from app.providers.vectorstore.chroma import ChromaVectorStore

    return ChromaVectorStore(settings.knowledge_index_dir / "chroma")


def _qdrant(settings: Settings) -> VectorStore:
    from app.providers.vectorstore.qdrant import QdrantVectorStore

    return QdrantVectorStore(settings.knowledge_index_dir / "qdrant", url=settings.knowledge_qdrant_url)


_REGISTRY: dict[str, StoreBuilder] = {
    "chroma": _chroma,
    "qdrant": _qdrant,
    "memory": lambda _: MemoryVectorStore(),
}


def register_store(name: str, builder: StoreBuilder) -> None:
    _REGISTRY[name] = builder


def available_stores() -> list[str]:
    return sorted(_REGISTRY)


def create_vector_store(settings: Settings) -> VectorStore:
    builder = _REGISTRY.get(settings.knowledge_vector_store)
    if builder is None:
        raise VectorStoreError(
            f"Unknown vector store {settings.knowledge_vector_store!r}. "
            f"Available: {', '.join(available_stores())}"
        )
    return builder(settings)


class LazyVectorStore(VectorStore):
    """Creates the real store on first use: building the application (and its tests) never opens or
    creates an index on disk until knowledge is actually indexed or searched."""

    def __init__(self, build: Callable[[], VectorStore]) -> None:
        self._build = build
        self._store: VectorStore | None = None

    @property
    def name(self) -> str:  # type: ignore[override]
        return self._target().name

    def _target(self) -> VectorStore:
        if self._store is None:
            self._store = self._build()
        return self._store

    async def ensure(self, collection: str, dimension: int) -> None:
        await self._target().ensure(collection, dimension)

    async def exists(self, collection: str) -> bool:
        return await self._target().exists(collection)

    async def upsert(self, collection: str, records: Sequence[VectorRecord]) -> None:
        await self._target().upsert(collection, records)

    async def set_metadata(self, collection: str, ids: Sequence[str], values: Metadata) -> None:
        await self._target().set_metadata(collection, ids, values)

    async def delete(self, collection: str, ids: Sequence[str]) -> None:
        await self._target().delete(collection, ids)

    async def search(
        self, collection: str, vector: Sequence[float], k: int, where: MetadataFilter | None = None
    ) -> list[VectorHit]:
        return await self._target().search(collection, vector, k, where)

    async def keyword_search(
        self, collection: str, terms: Sequence[str], k: int, where: MetadataFilter | None = None
    ) -> list[VectorHit]:
        return await self._target().keyword_search(collection, terms, k, where)

    async def values(self, collection: str, key: str, value: str) -> dict[str, str]:
        return await self._target().values(collection, key, value)

    async def ids_where(self, collection: str, key: str, value: MetadataValue) -> set[str]:
        return await self._target().ids_where(collection, key, value)

    async def existing(self, collection: str, ids: Sequence[str]) -> set[str]:
        return await self._target().existing(collection, ids)

    async def count(self, collection: str) -> int:
        return await self._target().count(collection)

    async def drop(self, collection: str) -> None:
        await self._target().drop(collection)


def lazy_vector_store(settings: Settings) -> VectorStore:
    """The configured store, created on first use."""
    return LazyVectorStore(lambda: create_vector_store(settings))
