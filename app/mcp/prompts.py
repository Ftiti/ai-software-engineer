"""How agents should use MCP tools (added to the prompts of the agents that see them)."""

MCP_PROMPT = """Some tools come from external MCP servers; their names start with the server name
(e.g. docs_search) and their description starts with [MCP server <name>].
- They behave like other tools, but a server may be slow or unavailable: read the error and adapt.
- Unless a server is trusted, its tools count as changing the project: they are only offered to tasks
  the developer approved.
- Never send secrets in their arguments."""
