"""Deterministic fake embeddings and a sample project for knowledge tests (no network)."""

import hashlib
import math
import re
from collections.abc import Sequence

from app.providers.embeddings import EmbeddingProvider, Vector

DIMENSION = 1024
_WORD = re.compile(r"[A-Za-z0-9]+")


class FakeEmbeddings(EmbeddingProvider):
    """Hashed bag of words: texts sharing words get close vectors, like a (very) small real model."""

    name = "fake"
    default_model = "bag-of-words"

    def __init__(self, model: str | None = None, *, dimension: int = DIMENSION) -> None:
        super().__init__(model)
        self.dimension = dimension
        self.calls: list[int] = []  # batch sizes sent

    async def embed_documents(self, texts: Sequence[str]) -> list[Vector]:
        self.calls.append(len(texts))
        return [self._vector(t) for t in texts]

    async def embed_query(self, text: str) -> Vector:
        return self._vector(text)

    def _vector(self, text: str) -> Vector:
        vector = [0.0] * self.dimension
        for word in _WORD.findall(text):
            token = word.lower().removesuffix("s")
            if len(token) < 2:
                continue
            index = int(hashlib.md5(token.encode()).hexdigest(), 16) % self.dimension
            vector[index] += 1.0
        if not any(vector):
            vector[0] = 1.0  # a text without words still gets a valid vector
        norm = math.sqrt(sum(x * x for x in vector))
        return [x / norm for x in vector]


CORPUS: dict[str, str] = {
    "README.md": """\
# Demo shop

A small online shop.

## Installation

Install the dependencies with `uv sync`, then run `uv run python -m shop`.

## Payments

Payments go through the Stripe payment provider. Refunds are supported for 30 days.

## Authentication

Users log in with JWT tokens that expire after one hour.
""",
    "docs/architecture.md": """\
# Architecture

## Layers

Requests go through controllers, then services, then repositories that talk to the database.

## Caching

Product pages are cached in Redis. The cache invalidation strategy clears a product's entry when it changes.
""",
    "docs/api.md": """\
# API

## POST /orders

Creates an order from the cart and returns its id.

## GET /orders/{id}

Returns one order with its items and status.
""",
    "CHANGELOG.md": """\
# Changelog

## 1.2.0

Added refunds of payments.

## 1.1.0

Added login with JWT tokens.
""",
    "shop/__init__.py": "",
    "shop/payments.py": '''\
"""Payments through an external gateway."""

import stripe


class PaymentGateway:
    """Charges and refunds payments."""

    def charge(self, amount: int) -> str:
        return stripe.charge(amount)

    def refund(self, payment_id: str) -> None:
        stripe.refund(payment_id)
''',
    "shop/auth.py": '''\
"""Authentication with JWT tokens."""


def create_token(user: str) -> str:
    """Create a signed JWT token for the user."""
    return f"token-{user}"


def verify_token(token: str) -> bool:
    """Verify the JWT token signature and expiry."""
    return token.startswith("token-")
''',
    "shop/cart.py": '''\
"""Shopping cart."""


class Cart:
    def __init__(self) -> None:
        self.items: list[tuple[str, int]] = []

    def add_item(self, name: str, price: int) -> None:
        self.items.append((name, price))

    def total(self) -> int:
        """Total price of the items in the cart."""
        return sum(price for _, price in self.items)
''',
    "tests/test_cart.py": """\
from shop.cart import Cart


def test_an_empty_cart_has_a_zero_total():
    assert Cart().total() == 0
""",
    "frontend/app.js": """\
// Renders the product list in the browser.
function renderProductList(products) {
  return products.map((product) => `<li>${product.name}</li>`).join("");
}
""",
    "pyproject.toml": '[project]\nname = "demo-shop"\ndependencies = ["stripe"]\n',
    ".env": "STRIPE_KEY=sk_live_SUPER_SECRET\n",
    "docs/manual.pdf": "%PDF-1.4 not really a pdf\n",
    "package-lock.json": "{}\n",
    "logo.png": "not an image",
}

# (question, the file that must rank first) — SC-001.
QUESTIONS: list[tuple[str, str]] = [
    ("installation instructions with uv sync", "README.md"),
    ("PaymentGateway refund", "shop/payments.py"),
    ("verify the JWT token signature", "shop/auth.py"),
    ("Redis cache invalidation strategy", "docs/architecture.md"),
    ("what changed in version 1.2.0", "CHANGELOG.md"),
    ("POST /orders creates an order", "docs/api.md"),
    ("total price of the items in the cart", "shop/cart.py"),
    ("test an empty cart total", "tests/test_cart.py"),
    ("render the product list in the browser", "frontend/app.js"),
    ("controllers services repositories layers", "docs/architecture.md"),
]
