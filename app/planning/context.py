"""Ports through which the planner sees the outside world, by name and read-only.

* :class:`ContextProvider`: what the project looks like (built from the Project Model by the
  planning capability). The planner never reads files itself.
* :class:`CapabilityCatalog`: which capabilities the executing agents will have. Tasks name the
  capabilities they need; the planner never imports one.
"""

from collections.abc import Iterable
from typing import Protocol

from app.planning.schemas import PlanContext

KNOWN_CAPABILITIES = ("filesystem", "code_intelligence", "terminal", "git", "project", "knowledge")


class ContextProvider(Protocol):
    async def context(self, path: str) -> PlanContext | None:
        """Read-only context of the project containing ``path``; None when unavailable.

        Raises ``InvalidRequest`` when ``path`` is not a project folder of the workspace."""
        ...


class CapabilityCatalog:
    """``available``: capabilities the executing agents have now; ``known``: every capability that
    exists (a known one may be disabled by configuration, e.g. ``GIT_ENABLED=false``)."""

    def __init__(
        self, available: Iterable[str] = KNOWN_CAPABILITIES, known: Iterable[str] = KNOWN_CAPABILITIES
    ) -> None:
        self._available = frozenset(available)
        self._known = frozenset(known) | self._available

    @property
    def names(self) -> list[str]:
        return sorted(self._available)

    def knows(self, name: str) -> bool:
        return name in self._known

    def has(self, name: str) -> bool:
        return name in self._available
