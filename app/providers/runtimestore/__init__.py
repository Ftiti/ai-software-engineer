"""Execution history of the agent runtime (constitution 1.3.0: the only place, with the memory store,
that opens a database). SQLite by default; in-process for tests."""

from app.providers.runtimestore.base import ExecutionStore, StoredEvent, StoredExecution, StoreError
from app.providers.runtimestore.factory import (
    LazyExecutionStore,
    create_execution_store,
    lazy_execution_store,
    register_store,
)
from app.providers.runtimestore.memory import InProcessExecutionStore

__all__ = [
    "ExecutionStore",
    "InProcessExecutionStore",
    "LazyExecutionStore",
    "StoreError",
    "StoredEvent",
    "StoredExecution",
    "create_execution_store",
    "lazy_execution_store",
    "register_store",
]
