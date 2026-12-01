"""Memory engine: contextual memory for every agent.

engine.py ─► manager.py (type ─► store, scopes, purge) ─► stores/ (one interface, five types)
          ─► retriever.py (meaning + keywords + recency + importance) ─► cache.py
          ─► compression.py (rolling summary, decisions kept) ─► summarizer.py (LLM ─► extractive)
privacy.py redacts secrets before anything is stored; embeddings.py is the semantic index.
Storage, embeddings and vectors are providers (app/providers); the engine knows their contracts only.
"""

from app.memory.cache import MemoryVersion, RecallCache
from app.memory.clock import Clock, SystemClock
from app.memory.compression import CompressionPolicy
from app.memory.embeddings import VectorSemanticIndex
from app.memory.engine import MemoryEngine
from app.memory.manager import MemoryManager
from app.memory.privacy import Redactor
from app.memory.retriever import MemoryRetriever
from app.memory.schemas import (
    CompressionReport,
    MemoryContext,
    MemoryHit,
    MemoryItem,
    MemoryKind,
    MemoryPatch,
    MemoryQuery,
    MemoryType,
    NewMemory,
    RecallResult,
    RecordedMessage,
    Summary,
    SummaryMethod,
)
from app.memory.store import MemoryStore, SemanticIndex, SemanticUnavailable, Summarizer, SummaryText
from app.memory.stores import MEMORY_TYPES, BaseMemoryStore
from app.memory.summarizer import ExtractiveSummarizer, FallbackSummarizer, LLMSummarizer

__all__ = [
    "MEMORY_TYPES",
    "BaseMemoryStore",
    "Clock",
    "CompressionPolicy",
    "CompressionReport",
    "ExtractiveSummarizer",
    "FallbackSummarizer",
    "LLMSummarizer",
    "MemoryContext",
    "MemoryEngine",
    "MemoryHit",
    "MemoryItem",
    "MemoryKind",
    "MemoryManager",
    "MemoryPatch",
    "MemoryQuery",
    "MemoryRetriever",
    "MemoryStore",
    "MemoryType",
    "MemoryVersion",
    "NewMemory",
    "RecallCache",
    "RecallResult",
    "RecordedMessage",
    "Redactor",
    "SemanticIndex",
    "SemanticUnavailable",
    "Summarizer",
    "Summary",
    "SummaryMethod",
    "SummaryText",
    "SystemClock",
    "VectorSemanticIndex",
]
