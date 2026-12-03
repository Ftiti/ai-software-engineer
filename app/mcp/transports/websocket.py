"""WebSocket: one connection with the ``mcp`` subprotocol (headers supported for authentication)."""

from typing import ClassVar

from pydantic import Field, field_validator

from app.mcp.authentication import Credentials, Lookup, refuse_literal_secrets
from app.mcp.transport import Transport, expand_all, register_transport
from app.providers.mcp import Endpoint


@register_transport
class WebSocketTransport(Transport):
    kinds: ClassVar[tuple[str, ...]] = ("websocket", "ws")

    url: str = Field(pattern=r"^wss?://")
    headers: dict[str, str] = Field(default_factory=dict)

    @field_validator("headers")
    @classmethod
    def _no_literal_secret(cls, headers: dict[str, str]) -> dict[str, str]:
        refuse_literal_secrets(headers, header=True, where="Header")
        return headers

    @property
    def type(self) -> str:
        return "websocket"

    def endpoint(self, credentials: Credentials, lookup: Lookup) -> Endpoint:
        headers = {**expand_all(self.headers, lookup), **credentials.headers}
        return Endpoint(transport="websocket", url=self.url, headers=headers)

    def describe(self) -> str:
        return f"websocket: {self.url}"
