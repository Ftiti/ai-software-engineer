"""Errors of the MCP layer. Messages are readable: they reach the developer and the LLM."""


class MCPError(Exception):
    """Base class: an expected failure, reported, never a crash."""


class InvalidServerConfig(MCPError):
    """A server declaration is invalid (transport, names, a secret written literally…)."""


class ServerNotFound(MCPError):
    """No server has this name."""


class ToolNotFound(MCPError):
    """No MCP tool has this qualified name."""


class ServerUnavailable(MCPError):
    """The server cannot be reached now."""


class MCPTimeout(MCPError):
    """The server did not answer in time."""


class AuthenticationError(MCPError):
    """Credentials are missing or refused."""


class AuthenticationUnavailable(AuthenticationError):
    """The authentication scheme is declared but not implemented yet (OAuth, enterprise)."""


class IncompatibleServer(MCPError):
    """The server's version is below the declared minimum."""


class ToolCallError(MCPError):
    """The tool answered with an error."""


class InvalidArguments(MCPError):
    """Tool arguments that cannot be sent (not JSON)."""
