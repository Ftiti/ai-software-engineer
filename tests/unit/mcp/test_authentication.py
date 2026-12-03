"""Pluggable authentication: none, API key from the environment, OAuth declared (FR-008, US4)."""

import pytest

from app.mcp import (
    ApiKeyAuth,
    AuthenticationError,
    AuthenticationLayer,
    AuthenticationUnavailable,
    Authenticator,
    AuthSpec,
    Credentials,
    register_authenticator,
)
from app.mcp.authentication import literal_secret

ENV = {"DOCS_TOKEN": "s3cr3t"}


async def credentials(auth: dict[str, object], *, stdio: bool = False) -> Credentials:
    return await AuthenticationLayer(ENV.get).credentials(AuthSpec.model_validate(auth), stdio=stdio)


async def test_local_servers_need_nothing() -> None:
    assert await credentials({}) == Credentials()


async def test_api_key_as_header_or_environment() -> None:
    assert (await credentials({"type": "api_key", "env": "DOCS_TOKEN"})).headers == {
        "Authorization": "Bearer s3cr3t"
    }
    raw = await credentials({"type": "api_key", "env": "DOCS_TOKEN", "header": "X-Api-Key", "scheme": ""})
    assert raw.headers == {"X-Api-Key": "s3cr3t"}
    stdio = await credentials({"type": "api_key", "env": "DOCS_TOKEN", "envAs": "SERVICE_KEY"}, stdio=True)
    assert stdio.env == {"SERVICE_KEY": "s3cr3t"} and stdio.headers == {}
    assert "s3cr3t" not in repr(stdio) and "SERVICE_KEY" in repr(stdio)


@pytest.mark.parametrize(
    ("auth", "error"),
    [
        ({"type": "api_key"}, 'needs "env"'),
        ({"type": "api_key", "env": "NOT_SET"}, "NOT_SET is not set"),
    ],
)
async def test_missing_keys_are_explained(auth: dict[str, object], error: str) -> None:
    with pytest.raises(AuthenticationError, match=error):
        await credentials(auth)


async def test_oauth_is_declared_but_not_available_yet() -> None:
    with pytest.raises(AuthenticationUnavailable, match="OAuth is declared"):
        await credentials({"type": "oauth", "options": {"issuer": "https://login.example.com"}})


async def test_enterprise_schemes_plug_in() -> None:
    class Sso(ApiKeyAuth):
        type = "api_key"  # replaces the built-in scheme for the test, then restored

        async def credentials(self, auth, *, stdio, lookup):  # type: ignore[no-untyped-def]
            return Credentials(headers={"X-SSO": "ticket"})

    original = ApiKeyAuth()
    register_authenticator(Sso())
    try:
        assert (await credentials({"type": "api_key", "env": "DOCS_TOKEN"})).headers == {"X-SSO": "ticket"}
    finally:
        register_authenticator(original)
    assert isinstance(original, Authenticator)


@pytest.mark.parametrize(
    ("name", "value", "header", "secret"),
    [
        ("Authorization", "Bearer abc", True, True),
        ("Authorization", "Bearer ${TOKEN}", True, False),
        ("X-Request-Id", "42", True, False),
        ("OPENAI_API_KEY", "sk-1", False, True),
        ("DB_PASSWORD", "${DB_PASSWORD}", False, False),
        ("LOG_LEVEL", "debug", False, False),
    ],
)
def test_literal_secret_detection(name: str, value: str, header: bool, secret: bool) -> None:
    assert literal_secret(name, value, header=header) is secret
