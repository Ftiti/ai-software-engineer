"""Instructions given to agents that have the knowledge tools."""

KNOWLEDGE_PROMPT = """\
You can search the project's documentation and code with the knowledge tools. Rules:

- Index the project once with index_project (it is incremental: calling it again only processes
  changed files). If the report says complete=false, call it again until it is complete.
- Before planning or changing code, use retrieve_context (or search_knowledge) to find how the
  project already does it: conventions, existing components, architecture decisions.
- Cite what you use with its [number] and path:lines. Never invent documentation that was not returned.
- Use hybrid search (default) for questions; add exact identifiers (class or function names) to the
  query when you know them. Filter by kinds (architecture, api, readme, source, test...) or path_prefix
  to narrow the search.
- If the index may be stale after big changes, call index_project again; use rebuild_index only after
  changing the embedding model.
"""
