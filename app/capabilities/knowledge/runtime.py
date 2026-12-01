"""Adapter: the Knowledge Engine as a context source of the agent runtime."""

from app.knowledge import KnowledgeEngine
from app.knowledge.exceptions import KnowledgeError
from app.runtime import ContextPiece, ExecutionContext, SourceUnavailable


class KnowledgeContextSource:
    """Implements :class:`app.runtime.ContextSource`: passages of the project relevant to the request."""

    name = "knowledge"
    kind = "knowledge"

    def __init__(self, engine: KnowledgeEngine, *, max_chars: int = 3000) -> None:
        self._engine = engine
        self._max_chars = max_chars

    async def load(self, context: ExecutionContext) -> ContextPiece:
        try:
            block = await self._engine.retrieve_context(
                context.request, max_chars=self._max_chars, path=context.project_path
            )
        except KnowledgeError as exc:
            raise SourceUnavailable(str(exc)) from exc
        return ContextPiece(source=self.name, kind=self.kind, text=block.context, citations=block.citations)
