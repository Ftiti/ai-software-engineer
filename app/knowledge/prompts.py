"""Text templates of the knowledge engine (context blocks given to agents)."""

CONTEXT_HEADER = "Project knowledge for: {query}\nQuote sources by their [number] and path.\n"
CONTEXT_ENTRY = "\n[{number}] {citation}{section}\n{text}\n"
NO_CONTEXT = "No indexed project knowledge matches: {query}"
