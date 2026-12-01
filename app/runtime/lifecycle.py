"""Enforces the state machine (:mod:`app.runtime.state`) and announces every change (``StateChanged``)."""

from app.runtime.context import ExecutionContext
from app.runtime.events import EventBus, StateChanged
from app.runtime.exceptions import InvalidTransition
from app.runtime.state import RuntimeState, can_transition


class Lifecycle:
    def __init__(self, bus: EventBus) -> None:
        self._bus = bus

    async def transition(self, context: ExecutionContext, target: RuntimeState) -> ExecutionContext:
        if not can_transition(context.state, target):
            raise InvalidTransition(f"An execution cannot go from {context.state} to {target}")
        changed = context.evolve(state=target)
        await self._bus.publish(
            StateChanged(
                execution_id=context.execution_id,
                session_id=context.session_id,
                trace_id=context.trace_id,
                previous=context.state,
                current=target,
            )
        )
        return changed
