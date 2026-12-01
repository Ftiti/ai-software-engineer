"""Instructions given to agents that have the memory tools."""

MEMORY_PROMPT = """\
You have a memory. Rules:

- When the developer takes a decision about the project (a technology, a convention, an architecture
  choice), store it with remember (type "project", kind "decision", and a short "subject" such as
  "database" so a later decision on the same subject replaces it).
- Store the developer's lasting preferences with remember (type "long_term", kind "preference").
- Before planning or changing code, use recall to find past decisions and preferences that apply, and
  follow them. Mention which memory you rely on.
- Never store secrets: they are redacted anyway.
- Use forget when the developer asks you to forget something, and summarize_memory to review a scope.
"""
