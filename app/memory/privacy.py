"""Secret redaction: secrets never enter memory.

Every memory's content and string metadata goes through :class:`Redactor` before it is stored or
embedded. Each rule replaces what it matches (or only its secret part) with ``[REDACTED]``. Rules are a
table: add one to cover another kind of secret.
"""

import re
from dataclasses import dataclass

MASK = "[REDACTED]"


@dataclass(frozen=True)
class RedactionRule:
    name: str
    pattern: re.Pattern[str]
    group: int = 0  # the group holding the secret (0 = the whole match)


RULES: tuple[RedactionRule, ...] = (
    RedactionRule(
        "private key",
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    ),
    RedactionRule("OpenAI key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{16,}")),
    RedactionRule("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    RedactionRule(
        "GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})")
    ),
    RedactionRule("Slack token", re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}")),
    RedactionRule("Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}")),
    RedactionRule("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    RedactionRule("URL credentials", re.compile(r"(?<=://)([^/\s:@]+:[^/\s@]+)(?=@)"), 1),
    RedactionRule(
        "assigned secret",
        re.compile(
            r"(?i)\b(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|client[_-]?secret"
            r"|mot de passe)"
            r"\s*[:=]\s*['\"]?([^\s'\"]{4,})"
        ),
        1,
    ),
)


class Redactor:
    def __init__(self, rules: tuple[RedactionRule, ...] = RULES) -> None:
        self._rules = rules

    def redact(self, text: str) -> tuple[str, int]:
        """``text`` with every secret masked, and the number of secrets masked."""
        count = 0
        for rule in self._rules:

            def mask(match: re.Match[str], group: int = rule.group) -> str:
                nonlocal count
                if MASK in match.group(group):
                    return match.group(0)
                count += 1
                start, end = match.start(group) - match.start(0), match.end(group) - match.start(0)
                whole = match.group(0)
                return whole[:start] + MASK + whole[end:]

            text = rule.pattern.sub(mask, text)
        return text, count
