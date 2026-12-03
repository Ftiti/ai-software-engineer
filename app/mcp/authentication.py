"""Authentication of MCP servers: pluggable, secrets only from the environment.

* ``none``: local servers (the default);
* ``api_key``: a key or token read from an environment variable, sent as a header (HTTP, SSE, WebSocket)
  or given to a stdio server as an environment variable;
* ``oauth``: declared, reported as not available yet (a later sprint implements it behind this port).

Secrets are never written in configuration files: sensitive headers and environment entries must be
``${VAR}`` references, expanded at connect time. :class:`Credentials` never prints its values.
"""

import re
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.mcp.exceptions import AuthenticationError, AuthenticationUnavailable, InvalidServerConfig

Lookup = Callable[[str], str | None]  # environment variable name -> value

_REFERENCE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_SENSITIVE_HEADER = re.compile(
    r"(?i)^(authorization|proxy-authorization|cookie|x-api-key|api-key|.*token.*|.*secret.*|.*-key)$"
)
_SENSITIVE_ENV = re.compile(r"(?i)(key|token|secret|password|passwd|credential)")


class AuthSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    type: Literal["none", "api_key", "oauth"] = "none"
    env: str | None = Field(default=None, description="Environment variable holding the key")
    header: str = "Authorization"
    scheme: str = Field(default="Bearer", description="Prefix of the header value; empty = the raw key")
    env_as: str | None = Field(default=None, alias="envAs", description="stdio: variable given to the server")
    options: dict[str, str] = Field(default_factory=dict, description="Scheme options (OAuth: issuer…)")


@dataclass(frozen=True)
class Credentials:
    headers: Mapping[str, str] = field(default_factory=dict)
    env: Mapping[str, str] = field(default_factory=dict)

    def __repr__(self) -> str:
        return f"Credentials(headers={sorted(self.headers)}, env={sorted(self.env)})"


NO_CREDENTIALS = Credentials()


def literal_secret(name: str, value: str, *, header: bool) -> bool:
    """A sensitive header or environment entry written as a literal value instead of ``${VAR}``."""
    sensitive = _SENSITIVE_HEADER.match(name) if header else _SENSITIVE_ENV.search(name)
    return bool(sensitive) and not _REFERENCE.search(value)


def refuse_literal_secrets(values: Mapping[str, str] | None, *, header: bool, where: str) -> None:
    for name, value in (values or {}).items():
        if literal_secret(name, value, header=header):
            raise InvalidServerConfig(
                f'{where} {name!r} looks like a secret written in the file: use "${{VAR}}" and set the '
                'environment variable, or an "auth" block'
            )


def expand(value: str, lookup: Lookup) -> str:
    """Replace ``${VAR}`` references by the environment's values."""

    def replace(match: re.Match[str]) -> str:
        found = lookup(match.group(1))
        if found is None:
            raise AuthenticationError(f"The environment variable {match.group(1)} is not set")
        return found

    return _REFERENCE.sub(replace, value)


class Authenticator(ABC):
    type: ClassVar[str]

    @abstractmethod
    async def credentials(self, auth: AuthSpec, *, stdio: bool, lookup: Lookup) -> Credentials: ...


class NoAuth(Authenticator):
    type = "none"

    async def credentials(self, auth: AuthSpec, *, stdio: bool, lookup: Lookup) -> Credentials:
        return NO_CREDENTIALS


class ApiKeyAuth(Authenticator):
    type = "api_key"

    async def credentials(self, auth: AuthSpec, *, stdio: bool, lookup: Lookup) -> Credentials:
        if not auth.env:
            raise AuthenticationError('An api_key authentication needs "env": the variable holding the key')
        key = lookup(auth.env)
        if not key:
            raise AuthenticationError(f"The environment variable {auth.env} is not set")
        if stdio:
            return Credentials(env={auth.env_as or auth.env: key})
        value = f"{auth.scheme} {key}" if auth.scheme else key
        return Credentials(headers={auth.header: value})


class OAuthAuth(Authenticator):
    type = "oauth"

    async def credentials(self, auth: AuthSpec, *, stdio: bool, lookup: Lookup) -> Credentials:
        raise AuthenticationUnavailable(
            "OAuth is declared for this server but not implemented yet: use an api_key token meanwhile"
        )


_AUTHENTICATORS: dict[str, Authenticator] = {a.type: a for a in (NoAuth(), ApiKeyAuth(), OAuthAuth())}


def register_authenticator(authenticator: Authenticator) -> None:
    """Add or replace a scheme (enterprise SSO, a token broker…)."""
    _AUTHENTICATORS[authenticator.type] = authenticator


class AuthenticationLayer:
    def __init__(self, lookup: Lookup, authenticators: Mapping[str, Authenticator] | None = None) -> None:
        self._lookup = lookup
        self._authenticators = authenticators

    @property
    def lookup(self) -> Lookup:
        return self._lookup

    async def credentials(self, auth: AuthSpec, *, stdio: bool) -> Credentials:
        registry = self._authenticators if self._authenticators is not None else _AUTHENTICATORS
        authenticator = registry.get(auth.type)
        if authenticator is None:
            raise AuthenticationUnavailable(f"Unknown authentication {auth.type!r}")
        return await authenticator.credentials(auth, stdio=stdio, lookup=self._lookup)
