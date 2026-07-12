"""Episodic memory: similar past ticket resolutions via pgvector."""
from __future__ import annotations

import os
from typing import cast

import psycopg
from langchain_core.embeddings import Embeddings

from app.llm import get_embeddings

DEFAULT_DSN = "postgresql://postgres:postgres@localhost:5432/monk"


def _vec_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def similar_past_cases(ticket_text: str, domain: str, k: int = 3) -> list[dict]:
    """Return the k most similar past resolutions for this domain."""
    dsn = os.getenv("POSTGRES_DSN", "").strip() or DEFAULT_DSN
    embedder = cast(Embeddings, get_embeddings())
    query_vec = _vec_literal(embedder.embed_query(ticket_text))

    try:
        with psycopg.connect(dsn, connect_timeout=5) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT ticket_text, resolution_text,
                       1 - (embedding <=> %s::vector) AS score
                FROM past_resolutions
                WHERE domain = %s
                ORDER BY embedding <=> %s::vector
                LIMIT %s
                """,
                (query_vec, domain, query_vec, k),
            )
            rows = cur.fetchall()
    except Exception as exc:
        print(f"[similar_past_cases] DB unavailable ({exc}); returning [].")
        return []

    return [
        {
            "ticket_text": str(ticket_text),
            "resolution_text": str(resolution_text),
            "score": float(score),
        }
        for ticket_text, resolution_text, score in rows
    ]
