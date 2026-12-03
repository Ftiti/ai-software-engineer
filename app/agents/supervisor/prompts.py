"""Prompts of the Supervisor: choosing an agent when rules cannot, and narrating the report."""

SELECTION_PROMPT = """You are the SUPERVISOR of an AI software engineering team. Choose the ONE agent best
suited to the task below, among the candidates.
Answer with JSON only: {{"agent": "<name>", "reason": "<short>"}}.

Task {task_id}: {title}
Kind: {kind}. Changes the project: {modifies}.
{description}

Candidates:
{candidates}"""

REPORT_PROMPT = """You are the SUPERVISOR of an AI software engineering team. Write a short report (at most 12
lines) for the developer about the request below, from the facts given. Say what was achieved, what failed
and why, what was skipped, and the next steps. Do not invent anything. Answer in the language of the request.

# Request
{objective}

# Facts (JSON)
{facts}"""
