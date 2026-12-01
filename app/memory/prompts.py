"""Prompts of the memory engine."""

SUMMARY_PROMPT = """\
You summarize a conversation between a developer and an AI software engineer, so the agent can continue
the work later without the full history. Write in English, at most {max_words} words, as plain text:

- what the developer wants (goals, constraints);
- every decision taken, stated exactly ("We use PostgreSQL", "Auth uses JWT tokens");
- what was done and what remains to do.

Never include secrets. Do not invent anything that is not in the conversation.
{previous}
Conversation:
{conversation}
"""

PREVIOUS_SUMMARY = "\nSummary of the earlier part of the conversation (keep its decisions):\n{summary}\n"
