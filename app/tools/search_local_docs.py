"""Semantic search over the ingested pgvector document corpus."""
from __future__ import annotations

import os
import re
from typing import cast

from langchain_core.embeddings import Embeddings
from langchain_core.tools import tool

from app.llm import get_embeddings

DEFAULT_DSN = "postgresql://postgres:postgres@localhost:5432/monk"


def _sanitize_table(table: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
        raise ValueError(f"invalid table name: {table!r}")
    return table


def _vec_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def _mock(query: str) -> list[dict]:
    return [
        {
            "chunk_id": "mock-1",
            "source_url": "https://docs.example.com/mock",
            "score": 1.0,
            "text": query,
        }
    ]


@tool
def search_local_docs(query: str, k: int = 5, table: str = "docs") -> list[dict]:
    """Search the ingested document corpus for content relevant to a query."""
    table = _sanitize_table(table)
    dsn = os.getenv("POSTGRES_DSN", "").strip() or DEFAULT_DSN

    embedder = cast(Embeddings, get_embeddings())
    query_vec = _vec_literal(embedder.embed_query(query))

    try:
        import psycopg
        from psycopg import sql

        stmt = sql.SQL(
            """
            SELECT chunk_id, source_url, 1 - (embedding <=> %s::vector) AS score, text
            FROM {table}
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """
        ).format(table=sql.Identifier(table))
        with psycopg.connect(dsn, connect_timeout=5) as conn, conn.cursor() as cur:
            cur.execute(stmt, (query_vec, query_vec, k))
            rows = cur.fetchall()
    except Exception as exc:
        print(f"[search_local_docs] DB unavailable ({exc}); returning mock result.")
        return _mock(query)

    if not rows:
        return _mock(query)

    return [
        {
            "chunk_id": str(chunk_id),
            "source_url": str(source_url),
            "score": float(score),
            "text": str(text),
        }
        for chunk_id, source_url, score, text in rows
    ]
