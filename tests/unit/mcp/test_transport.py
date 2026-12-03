"""The transport abstraction: short forms, validation, endpoints, no literal secret, registration (FR-009)."""

from typing import ClassVar

import pytest

from app.mcp import (
    Credentials,
    HttpTransport,
    InvalidServerConfig,
    StdioTransport,
    Transport,
    WebSocketTransport,
    parse_transport,
    register_transport,
)
from app.mcp.exceptions import AuthenticationError
from app.mcp.transport import transport_types
from app.providers.mcp import Endpoint

ENV = {"DOCS_TOKEN": "s3cr3t", "HOME_DIR": "/home/dev"}.get


@pytest.mark.parametrize(
    ("entry", "kind", "cls"),
    [
        ({"command": "npx", "args": ["-y", "server"]}, "stdio", StdioTransport),
        ({"url": "http://localhost:8000/mcp"}, "streamable_http", HttpTransport),
        ({"url": "https://x.io/mcp", "transport": "sse"}, "sse", HttpTransport),
        ({"url": "ws://localhost:8765/mcp/ws"}, "websocket", WebSocketTransport),
        ({"url": "wss://x.io/ws", "type": "websocket"}, "websocket", WebSocketTransport),
    ],
)
def test_short_and_explicit_forms(entry: dict[str, object], kind: str, cls: type[Transport]) -> None:
    transport = parse_transport({**entry, "enabled": True, "auth": {}})  # other keys are not its business
    assert isinstance(transport, cls) and transport.type == kind


@pytest.mark.parametrize(
    ("entry", "error"),
    [
        ({}, 'needs "command"'),
        ({"transport": "carrier-pigeon", "url": "x"}, "Unknown transport"),
        ({"url": "ftp://x"}, "Invalid streamable_http transport"),
        ({"transport": "websocket", "url": "http://x"}, "Invalid websocket transport"),
        ({"command": ""}, "Invalid stdio transport"),
    ],
)
def test_invalid_transports(entry: dict[str, object], error: str) -> None:
    with pytest.raises(InvalidServerConfig, match=error):
        parse_transport(entry)


@pytest.mark.parametrize(
    "entry",
    [
        {"url": "http://x/mcp", "headers": {"Authorization": "Bearer abc"}},
        {"url": "ws://x/ws", "headers": {"X-Api-Key": "abc"}},
        {"command": "srv", "env": {"GITHUB_TOKEN": "ghp_123"}},
    ],
)
def test_literal_secrets_are_refused(entry: dict[str, object]) -> None:
    with pytest.raises(InvalidServerConfig, match=r"use \"\$\{VAR\}\""):
        parse_transport(entry)


def test_endpoints_expand_references_and_apply_credentials() -> None:
    http = parse_transport({"url": "https://docs/mcp", "headers": {"Authorization": "Bearer ${DOCS_TOKEN}"}})
    assert http.endpoint(Credentials(headers={"X-Extra": "1"}), ENV) == Endpoint(
        transport="streamable_http",
        url="https://docs/mcp",
        headers={"Authorization": "Bearer s3cr3t", "X-Extra": "1"},
    )
    stdio = parse_transport(
        {"command": "srv", "args": ["--root", "${HOME_DIR}"], "env": {"API_KEY": "${DOCS_TOKEN}"}}
    )
    endpoint = stdio.endpoint(Credentials(env={"OTHER": "x"}), ENV)
    assert endpoint.args == ("--root", "/home/dev") and endpoint.env == {"API_KEY": "s3cr3t", "OTHER": "x"}
    assert parse_transport({"command": "srv"}).endpoint(Credentials(), ENV).env is None  # safe default env
    with pytest.raises(AuthenticationError, match="MISSING is not set"):
        parse_transport({"url": "http://x/mcp", "headers": {"Authorization": "${MISSING}"}}).endpoint(
            Credentials(), ENV
        )


def test_descriptions_and_endpoints_never_show_secrets() -> None:
    http = parse_transport({"url": "https://docs/mcp", "headers": {"Authorization": "Bearer ${DOCS_TOKEN}"}})
    assert http.describe() == "streamable_http: https://docs/mcp"
    shown = repr(http.endpoint(Credentials(), ENV))
    assert "s3cr3t" not in shown and "Authorization" in shown


def test_new_transports_register() -> None:
    @register_transport
    class PipeTransport(Transport):
        kinds: ClassVar[tuple[str, ...]] = ("pipe",)
        path: str

        @property
        def type(self) -> str:
            return "pipe"

        def endpoint(self, credentials: Credentials, lookup) -> Endpoint:  # type: ignore[no-untyped-def]
            return Endpoint(transport="pipe", url=self.path)

        def describe(self) -> str:
            return f"pipe: {self.path}"

    assert "pipe" in transport_types()
    assert parse_transport({"transport": "pipe", "path": "/tmp/p"}).describe() == "pipe: /tmp/p"
