"""Hooks: enrich the context or veto a step (FR-011)."""

import pytest

from app.runtime import ExecutionContext, HookPoint, Hooks, RuntimeEngineError, RuntimeState, Vetoed
from tests.unit.runtime.conftest import FakeHandler, make_runtime, plan_of, task


async def test_hooks_enrich_in_order() -> None:
    hooks = Hooks()

    async def first(point: HookPoint, context: ExecutionContext) -> ExecutionContext:
        return context.evolve(metadata={**context.metadata, "order": "first"})

    async def second(point: HookPoint, context: ExecutionContext) -> None:
        assert context.metadata["order"] == "first"

    hooks.register(HookPoint.BEFORE_TASK, first)
    hooks.register(HookPoint.BEFORE_TASK, second)
    context = ExecutionContext(execution_id="e", request="r")
    assert (await hooks.run(HookPoint.BEFORE_TASK, context)).metadata == {"order": "first"}
    assert await hooks.run(HookPoint.AFTER_TASK, context) is context


async def test_a_hook_cannot_change_the_state() -> None:
    hooks = Hooks()

    async def sneaky(point: HookPoint, context: ExecutionContext) -> ExecutionContext:
        return context.evolve(state=RuntimeState.COMPLETED)

    hooks.register(HookPoint.BEFORE_PLANNING, sneaky)
    with pytest.raises(RuntimeEngineError, match="may not change"):
        await hooks.run(HookPoint.BEFORE_PLANNING, ExecutionContext(execution_id="e", request="r"))


async def test_hook_metadata_reaches_handlers_and_vetoes_fail_the_step() -> None:
    handler = FakeHandler()
    runtime = make_runtime(plan_of(task("T1"), task("T2")), handlers=[handler])

    async def tag(point: HookPoint, context: ExecutionContext) -> ExecutionContext:
        return context.evolve(metadata={**context.metadata, "tenant": "acme"})

    async def no_t2(point: HookPoint, context: ExecutionContext) -> None:
        if "T1" in context.outputs:
            raise Vetoed("T2 is not allowed today")

    runtime.hooks.register(HookPoint.BEFORE_PLANNING, tag)
    runtime.hooks.register(HookPoint.BEFORE_TASK, no_t2)
    result = await runtime.submit("work")
    assert handler.contexts[0].metadata["tenant"] == "acme" and handler.ran == ["T1"]
    assert result.state is RuntimeState.FAILED
    assert [(t.task_id, t.state, t.error) for t in result.tasks][1] == (
        "T2",
        "failed",
        "T2 is not allowed today",
    )


async def test_veto_before_planning_fails_the_execution() -> None:
    runtime = make_runtime(plan_of(task("T1")))

    async def closed(point: HookPoint, context: ExecutionContext) -> None:
        raise Vetoed("the platform is in maintenance")

    runtime.hooks.register(HookPoint.BEFORE_PLANNING, closed)
    result = await runtime.submit("work")
    assert result.state is RuntimeState.FAILED and "maintenance" in (result.error or "")
