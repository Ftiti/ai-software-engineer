"""stdio: the server is a local process started by the provider; messages go through stdin/stdout."""

from typing import ClassVar

from pydantic import Field, field_validator

from app.mcp.authentication import Credentials, Lookup, expand, refuse_literal_secrets
from app.mcp.transport import Transport, expand_all, register_transport
from app.providers.mcp import Endpoint


@register_transport
class StdioTransport(Transport):
    kinds: ClassVar[tuple[str, ...]] = ("stdio",)

    command: str = Field(min_length=1)
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] | None = None
    cwd: str | None = None

    @field_validator("env")
    @classmethod
    def _no_literal_secret(cls, env: dict[str, str] | None) -> dict[str, str] | None:
        refuse_literal_secrets(env, header=False, where="Environment variable")
        return env

    @property
    def type(self) -> str:
        return "stdio"

    def endpoint(self, credentials: Credentials, lookup: Lookup) -> Endpoint:
        env = {**expand_all(self.env, lookup), **credentials.env}
        return Endpoint(
            transport="stdio",
            command=self.command,
            args=tuple(expand(arg, lookup) for arg in self.args),
            env=env or None,  # None: the provider gives a safe default environment, never ours
            cwd=self.cwd,
        )

    def describe(self) -> str:
        return f"stdio: {' '.join([self.command, *self.args])}"
