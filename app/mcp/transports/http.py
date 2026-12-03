"""HTTP: streamable HTTP (the MCP standard) and SSE (kept for older servers)."""

from typing import ClassVar, Literal

from pydantic import Field, field_validator

from app.mcp.authentication import Credentials, Lookup, refuse_literal_secrets
from app.mcp.transport import Transport, expand_all, register_transport
from app.providers.mcp import Endpoint


@register_transport
class HttpTransport(Transport):
    kinds: ClassVar[tuple[str, ...]] = ("streamable_http", "http", "sse")

    transport: Literal["streamable_http", "http", "sse"] = "streamable_http"
    url: str = Field(pattern=r"^https?://")
    headers: dict[str, str] = Field(default_factory=dict)

    @field_validator("headers")
    @classmethod
    def _no_literal_secret(cls, headers: dict[str, str]) -> dict[str, str]:
        refuse_literal_secrets(headers, header=True, where="Header")
        return headers

    @property
    def type(self) -> str:
        return "sse" if self.transport == "sse" else "streamable_http"

    def endpoint(self, credentials: Credentials, lookup: Lookup) -> Endpoint:
        headers = {**expand_all(self.headers, lookup), **credentials.headers}
        return Endpoint(transport=self.type, url=self.url, headers=headers)

    def describe(self) -> str:
        return f"{self.type}: {self.url}"
