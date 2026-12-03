"""The Agent Registry: which specialized agents exist and what they can do.

The composition root registers the agents it built (found by scanning their packages); the Supervisor only
asks the registry. ``discover`` scores candidates for a task:

* +100 when the agent handles the task's kind;
* +10 per capability of the task the agent declares;
* an agent that may not modify is never a candidate for a task that modifies the project.
"""

from collections.abc import Iterable, Sequence

from app.agents.base.specialist import AgentProfile, SpecialistAgent
from app.agents.supervisor.exceptions import AgentAlreadyRegistered, AgentNotFound
from app.agents.supervisor.schemas import AgentRegistered, AgentUnregistered, Candidate
from app.runtime import EventBus

REGISTRY_EXECUTION = "registry"


class AgentRegistry:
    def __init__(self, agents: Iterable[SpecialistAgent] = (), *, bus: EventBus | None = None) -> None:
        self._agents: dict[str, SpecialistAgent] = {}
        self._bus = bus
        for agent in agents:
            self._add(agent, replace=False)

    async def register(self, agent: SpecialistAgent, *, replace: bool = False) -> None:
        self._add(agent, replace=replace)
        if self._bus is not None:
            await self._bus.publish(
                AgentRegistered(execution_id=REGISTRY_EXECUTION, agent=agent.profile.name)
            )

    async def unregister(self, name: str) -> None:
        self.get(name)
        del self._agents[name]
        if self._bus is not None:
            await self._bus.publish(AgentUnregistered(execution_id=REGISTRY_EXECUTION, agent=name))

    def _add(self, agent: SpecialistAgent, *, replace: bool) -> None:
        name = agent.profile.name
        if name in self._agents and not replace:
            raise AgentAlreadyRegistered(f"An agent named {name!r} is already registered")
        self._agents[name] = agent

    def get(self, name: str) -> SpecialistAgent:
        try:
            return self._agents[name]
        except KeyError:
            raise AgentNotFound(f"No agent named {name!r} (registered: {self.names()})") from None

    def __contains__(self, name: object) -> bool:
        return name in self._agents

    def names(self) -> list[str]:
        return sorted(self._agents)

    def profiles(self) -> list[AgentProfile]:
        return [self._agents[name].profile for name in self.names()]

    def capabilities(self) -> dict[str, list[str]]:
        """Capability -> the agents that use it."""
        found: dict[str, list[str]] = {}
        for profile in self.profiles():
            for capability in profile.capabilities:
                found.setdefault(capability, []).append(profile.name)
        return found

    def kinds(self) -> dict[str, list[str]]:
        """Task kind -> the agents made for it."""
        found: dict[str, list[str]] = {}
        for profile in self.profiles():
            for kind in profile.handles:
                found.setdefault(kind, []).append(profile.name)
        return found

    def discover(
        self, kind: str | None = None, capabilities: Sequence[str] = (), modifies: bool | None = None
    ) -> list[Candidate]:
        """The agents allowed to do such a task, best first (score, then name)."""
        candidates = []
        for profile in self.profiles():
            if modifies and not profile.may_modify:
                continue
            reasons: list[str] = []
            handles = kind is not None and kind in profile.handles
            score = 100 if handles else 0
            if handles:
                reasons.append(f"handles {kind}")
            shared = [c for c in capabilities if c in profile.capabilities]
            score += 10 * len(shared)
            if shared:
                reasons.append(f"uses {', '.join(shared)}")
            candidates.append(
                Candidate(
                    agent=profile.name,
                    score=score,
                    handles_kind=handles,
                    description=f"{profile.role}: {profile.description}",
                    reasons=reasons,
                )
            )
        return sorted(candidates, key=lambda c: (-c.score, c.agent))
