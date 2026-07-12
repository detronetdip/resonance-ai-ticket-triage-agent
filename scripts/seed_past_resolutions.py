"""Seed past_resolutions with sample episodic memory for each domain.

Usage:
    uv run python -m scripts.seed_past_resolutions
"""
from __future__ import annotations

import os
import uuid
from typing import cast

import psycopg
from langchain_core.embeddings import Embeddings

from app.llm import get_embeddings

DEFAULT_DSN = "postgresql://postgres:postgres@localhost:5432/monk"

_SAMPLES = [
    (
        "support",
        "MFA loop after password reset. Authenticator codes keep failing.",
        "Cleared browser cookies, synced authenticator clock, and reset MFA device. User confirmed login works.",
    ),
    (
        "support",
        "Refund not received after cancelling Pro plan.",
        "Verified billing ledger; issued refund to original payment method within 5-7 business days.",
    ),
    (
        "it-helpdesk",
        "VPN disconnects every hour on macOS.",
        "Updated VPN client to latest version and reissued certificate. Connection stable after change.",
    ),
    (
        "oncall",
        "Checkout service returning 503 errors.",
        "Scaled checkout replicas and cleared exhausted DB pool connections. Error rate returned to baseline.",
    ),
]


def _vec_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def seed() -> int:
    dsn = os.getenv("POSTGRES_DSN", "").strip() or DEFAULT_DSN
    embedder = cast(Embeddings, get_embeddings())
    texts = [f"{ticket}\n\n{resolution}" for _, ticket, resolution in _SAMPLES]
    vectors = embedder.embed_documents(texts)

    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        for (domain, ticket, resolution), vec in zip(_SAMPLES, vectors, strict=False):
            cur.execute(
                """
                INSERT INTO past_resolutions (id, domain, ticket_text, resolution_text, embedding)
                VALUES (%s, %s, %s, %s, %s::vector)
                ON CONFLICT (id) DO UPDATE
                    SET domain = EXCLUDED.domain,
                        ticket_text = EXCLUDED.ticket_text,
                        resolution_text = EXCLUDED.resolution_text,
                        embedding = EXCLUDED.embedding
                """,
                (uuid.uuid4().hex, domain, ticket, resolution, _vec_literal(vec)),
            )
        conn.commit()
    return len(_SAMPLES)


if __name__ == "__main__":
    import app  # noqa: F401 — load .env

    count = seed()
    print(f"Seeded {count} past resolution(s).")
