"""The transport abstraction: how to reach an MCP server, independent of the SDK.

A transport validates its configuration (refusing literal secrets), describes itself without secrets, and
builds the provider's :class:`~app.providers.mcp.Endpoint` from its settings and the credentials. New
transports register with :func:`register_transport`; the session, client and manager do not change.

Short forms of the ``mcpServers`` format: ``command`` = stdio; ``url`` = streamable HTTP, or WebSocket for
``ws://`` / ``wss://``.
"""

from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, ValidationError

from app.mcp.authentication import Credentials, Lookup, expand
from app.mcp.exceptions import InvalidServerConfig
from app.providers.mcp import Endpoint


class Transport(BaseModel, ABC):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kinds: ClassVar[tuple[str, ...]]

    @property
    @abstractmethod
    def type(self) -> str: ...

    @property
    def is_stdio(self) -> bool:
        return self.type == "stdio"

    @abstractmethod
    def endpoint(self, credentials: Credentials, lookup: Lookup) -> Endpoint:
        """The provider endpoint, with ``${VAR}`` references expanded and credentials applied."""

    @abstractmethod
    def describe(self) -> str:
        """A one-line description without secrets."""


_TRANSPORTS: dict[str, type[Transport]] = {}


def register_transport(cls: type[Transport]) -> type[Transport]:
    """Register a transport class for each of its ``kinds`` (usable as a decorator)."""
    for kind in cls.kinds:
        _TRANSPORTS[kind] = cls
    return cls


def transport_types() -> list[str]:
    return sorted(_TRANSPORTS)


def transport_keys() -> set[str]:
    """Every key a registered transport reads from a server entry."""
    return {"transport", "type"} | {name for cls in _TRANSPORTS.values() for name in cls.model_fields}


def parse_transport(entry: Mapping[str, Any]) -> Transport:
    """The transport of a server entry (only the keys of that transport are read)."""
    kind = entry.get("transport") or entry.get("type")
    if kind is None:
        url = str(entry.get("url", ""))
        kind = "stdio" if "command" in entry else "websocket" if url.startswith(("ws://", "wss://")) else None
        kind = kind or ("streamable_http" if url else None)
    if kind is None:
        raise InvalidServerConfig('A server needs "command" (stdio) or "url" (HTTP, WebSocket)')
    cls = _TRANSPORTS.get(str(kind))
    if cls is None:
        raise InvalidServerConfig(f"Unknown transport {kind!r}. Available: {transport_types()}")
    data = {k: v for k, v in entry.items() if k in cls.model_fields and k != "transport"}
    try:
        return cls.model_validate({**data, "transport": kind} if "transport" in cls.model_fields else data)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc'])) or kind}: {e['msg']}" for e in exc.errors())
        raise InvalidServerConfig(f"Invalid {kind} transport: {problems}") from exc


def expand_all(values: Mapping[str, str] | None, lookup: Lookup) -> dict[str, str]:
    return {name: expand(value, lookup) for name, value in (values or {}).items()}
