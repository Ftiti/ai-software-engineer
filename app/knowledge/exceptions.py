"""Errors of the knowledge engine. Messages are written for the LLM and the developer."""


class KnowledgeError(Exception):
    """Base class: an expected failure reported to the caller, never a crash."""


class NotIndexed(KnowledgeError):
    """The project has not been indexed yet."""


class EmbeddingError(KnowledgeError):
    """The embedding provider is unavailable, too slow or answered badly."""


class VectorStoreUnavailable(KnowledgeError):
    """The vector store is unavailable or misconfigured."""


class UnsupportedDocument(KnowledgeError):
    """No loader can read this document (or its library is not installed): reported as skipped."""


class UnreadableDocument(KnowledgeError):
    """The document could not be read (binary, too large, permission...): reported as skipped."""


class InvalidQuery(KnowledgeError):
    """The query, its filters or its parameters are invalid."""
