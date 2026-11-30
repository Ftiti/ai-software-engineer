"""Planner fixtures: a fake LLM (no network), fixed project contexts, and planners around them."""

from collections.abc import Callable

import pytest

from app.planning import (
    CachedInterpreter,
    CapabilityCatalog,
    FallbackInterpreter,
    LLMRequestInterpreter,
    Planner,
    PlanValidator,
    RuleBasedInterpreter,
    default_strategies,
)
from app.planning.schemas import PlanContext
from tests.conftest import FakeProvider, RecordingChatModel, fake_llm


class StaticContext:
    """A ContextProvider returning a fixed context and recording the paths asked."""

    def __init__(self, context: PlanContext | None) -> None:
        self.value = context
        self.paths: list[str] = []

    async def context(self, path: str) -> PlanContext | None:
        self.paths.append(path)
        return self.value


MakePlanner = Callable[..., Planner]


@pytest.fixture
def make_planner() -> MakePlanner:
    def make(
        *replies: str,
        context: PlanContext | None = None,
        retries: int = 1,
        llm: RecordingChatModel | None = None,
        provider: StaticContext | None = None,
    ) -> Planner:
        interpreter = (
            RuleBasedInterpreter()
            if not replies and llm is None
            else FallbackInterpreter(
                LLMRequestInterpreter(FakeProvider(llm or fake_llm(*replies)), retries=retries),
                RuleBasedInterpreter(),
            )
        )
        return Planner(
            CachedInterpreter(interpreter),
            default_strategies(),
            PlanValidator(CapabilityCatalog()),
            context=provider or StaticContext(context),
        )

    return make
