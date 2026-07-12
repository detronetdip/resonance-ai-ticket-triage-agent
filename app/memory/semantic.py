"""Per-user semantic memory backed by a LangGraph store."""
from __future__ import annotations

import os
import uuid
from typing import Any

from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore

_store: BaseStore | None = None
_pg_ctx: Any = None


def get_store() -> BaseStore:
    """Return a process-wide LangGraph store (in-memory or Postgres)."""
    global _store, _pg_ctx
    if _store is not None:
        return _store

    mode = os.getenv("MONK_MEMORY", "memory").strip().lower()
    if mode == "postgres":
        from langgraph.store.postgres import PostgresStore

        dsn = os.getenv(
            "POSTGRES_DSN",
            "postgresql://postgres:postgres@localhost:5432/monk",
        )
        _pg_ctx = PostgresStore.from_conn_string(dsn)
        _store = _pg_ctx.__enter__()
        _store.setup()
    else:
        _store = InMemoryStore()
    return _store


def _user_namespace(user_id: str) -> tuple[str, ...]:
    safe = user_id.replace("@", "_at_").replace(".", "_")
    return ("users", safe)


def recall_user(user_id: str, k: int = 3) -> list[dict]:
    """Return up to k remembered facts for a user."""
    store = get_store()
    items = store.search(_user_namespace(user_id), query="user facts preferences", limit=k)
    return [
        {
            "key": item.key,
            "content": str((item.value or {}).get("content", "")),
            "score": item.score,
        }
        for item in items
    ]


def remember_user(user_id: str, content: str) -> str:
    """Store a fact about a user. Returns the generated memory key."""
    store = get_store()
    key = uuid.uuid4().hex
    store.put(_user_namespace(user_id), key, {"content": content.strip(), "kind": "fact"})
    return key
