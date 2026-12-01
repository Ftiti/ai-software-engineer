"""Secret redaction (FR-011, SC-002)."""

import pytest

from app.memory import MemoryQuery, MemoryType, NewMemory, Redactor
from tests.unit.memory.conftest import PROJECT

SECRETS = [
    ("my key is sk-proj-AbCdEfGhIjKlMnOpQrStUv123", "sk-proj-AbCdEfGhIjKlMnOpQrStUv123"),
    ("aws AKIAIOSFODNN7EXAMPLE here", "AKIAIOSFODNN7EXAMPLE"),
    ("token ghp_abcdefghijklmnopqrstuvwxyz0123456789", "ghp_abcdefghijklmnopqrstuvwxyz0123456789"),
    ("slack xoxb-1234567890-abcdefghij", "xoxb-1234567890-abcdefghij"),
    ("google AIzaSyA-abcdefghijklmnopqrstuvwxyz12345", "AIzaSyA-abcdefghijklmnopqrstuvwxyz12345"),
    ("jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.abcdefghijklmnop", "eyJhbGciOiJIUzI1NiJ9"),
    ("db postgres://admin:hunter2@db.local/app", "admin:hunter2"),
    ("password = hunter22", "hunter22"),
    ('API_KEY: "abcd1234efgh"', "abcd1234efgh"),
    ("le mot de passe: azerty123", "azerty123"),
    ("-----BEGIN RSA PRIVATE KEY-----\nMIIEow\n-----END RSA PRIVATE KEY-----", "MIIEow"),
]


@pytest.mark.parametrize(("text", "secret"), SECRETS, ids=[s[1][:12] for s in SECRETS])
def test_secrets_are_redacted(text: str, secret: str) -> None:
    redacted, count = Redactor().redact(text)
    assert secret not in redacted and "[REDACTED]" in redacted and count >= 1


def test_ordinary_text_is_untouched() -> None:
    text = "We use PostgreSQL; the token bucket limits requests; password reset uses email."
    assert Redactor().redact(text) == (text, 0)


async def test_nothing_secret_is_stored_or_embedded(engine) -> None:  # type: ignore[no-untyped-def]
    item = await engine.remember(
        NewMemory(
            content="Deploy with password = hunter22 and key sk-proj-AbCdEfGhIjKlMnOpQrStUv123",
            metadata={"note": "postgres://admin:hunter2@db"},
        ),
        project=PROJECT,
    )
    assert "hunter22" not in item.content and "sk-proj" not in item.content
    assert item.metadata["note"] == "postgres://[REDACTED]@db" and item.metadata["redacted"] == 3
    hits = (await engine.recall(MemoryQuery(text="hunter22", types=[MemoryType.PROJECT]))).hits
    assert all("hunter22" not in h.item.content for h in hits)
