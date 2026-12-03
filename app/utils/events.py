"""A small in-process event bus, shared by every layer that publishes events (runtime, MCP).

Subscribers receive the events of a type and of its subclasses, in subscription order. An exception in
a subscriber is logged and ignored: observers never break the publisher.
"""

import logging
from collections.abc import Awaitable, Callable
from typing import Generic, TypeVar

logger = logging.getLogger(__name__)

E = TypeVar("E")


class EventBus(Generic[E]):
    def __init__(self) -> None:
        self._subscribers: list[tuple[type, Callable[[E], Awaitable[None]]]] = []

    def subscribe(
        self, event_type: type[E], subscriber: Callable[[E], Awaitable[None]]
    ) -> Callable[[], None]:
        """Receive events of ``event_type`` and its subclasses. Returns a function that unsubscribes."""
        entry = (event_type, subscriber)
        self._subscribers.append(entry)

        def unsubscribe() -> None:
            if entry in self._subscribers:
                self._subscribers.remove(entry)

        return unsubscribe

    async def publish(self, event: E) -> None:
        for event_type, subscriber in list(self._subscribers):
            if not isinstance(event, event_type):
                continue
            try:
                await subscriber(event)
            except Exception:  # a subscriber never breaks the publisher
                logger.exception("Event subscriber %r failed on %s", subscriber, type(event).__name__)
