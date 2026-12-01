"""Memory fixtures: a controllable clock, real SQLite in tmp_path, fake embeddings (no network)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.capabilities.memory import assemble_memory_engine
from app.config import Settings
from app.memory import MemoryEngine, Summarizer, VectorSemanticIndex
from app.providers.embeddings import EmbeddingService
from app.providers.memorystore import MemoryRepository
from app.providers.memorystore.sqlite import SqliteMemoryRepository
from app.providers.vectorstore import MemoryVectorStore
from tests.conftest import make_settings
from tests.unit.knowledge.fakes import FakeEmbeddings

START = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
PROJECT, OTHER_PROJECT, SESSION = "project-a", "project-b", "session-1"


class FakeClock:
    def __init__(self, start: datetime = START) -> None:
        self.current = start

    def now(self) -> datetime:
        return self.current

    def advance(self, **delta: float) -> None:
        self.current += timedelta(**delta)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(
        memory_dir=tmp_path / "memory", memory_conversation_max_messages=10, memory_conversation_keep_recent=4
    )


@pytest.fixture
def index() -> VectorSemanticIndex:
    return VectorSemanticIndex(EmbeddingService(FakeEmbeddings()), MemoryVectorStore())


MakeEngine = Callable[..., MemoryEngine]


@pytest.fixture
def make_engine(
    settings: Settings, clock: FakeClock, index: VectorSemanticIndex, tmp_path: Path
) -> MakeEngine:
    def make(
        repository: MemoryRepository | None = None,
        *,
        summarizer: Summarizer | None = None,
        semantic: bool = True,
        settings_: Settings | None = None,
    ) -> MemoryEngine:
        return assemble_memory_engine(
            settings_ or settings,
            repository=repository or SqliteMemoryRepository(tmp_path / "memory"),
            index=index if semantic else None,
            summarizer=summarizer,
            clock=clock,
        )

    return make


@pytest.fixture
def engine(make_engine: MakeEngine) -> MemoryEngine:
    return make_engine()
