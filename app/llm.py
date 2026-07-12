"""Provider-agnostic chat-model and embeddings factory.

Every Monk Technologies project imports `get_chat_model()` and `get_embeddings()`
from here. Swap Bedrock <-> Vertex by changing `MONK_MODEL` / `MONK_EMBEDDINGS`
in `.env`. Set either to `fake` to use the offline `FakeMonkChatModel` /
`FakeMonkEmbeddings` for local dry-runs without cloud credentials.
"""
from __future__ import annotations

import os
import re
from functools import lru_cache
from typing import Any

from langchain.chat_models import init_chat_model
from langchain.embeddings import init_embeddings

from app._fake_llm import (
    FakeMonkChatModel,
    FakeMonkEmbeddings,
    fake_chat_model,
    fake_embeddings,
    is_fake_chat_model,
    is_fake_embeddings,
)

DEFAULT_MODEL = "bedrock_converse:openai.gpt-oss-120b-1:0"
DEFAULT_EMBEDDINGS = "bedrock:amazon.titan-embed-text-v2:0"

# Bedrock Converse requires tool names to match [a-zA-Z0-9_-]+ (max 64 chars).
_BEDROCK_TOOL_NAME_RE = re.compile(r"[^a-zA-Z0-9_-]")


def sanitize_bedrock_tool_name(name: str) -> str:
    """Normalize a tool name for Bedrock Converse replay in multi-turn tool loops."""
    cleaned = _BEDROCK_TOOL_NAME_RE.sub("_", (name or "").strip())[:64]
    return cleaned or "_"


def _resolved_chat_name(name: str | None) -> str:
    return (name or os.getenv("MONK_MODEL") or DEFAULT_MODEL).strip()


def _resolved_embedding_name(name: str | None) -> str:
    return (name or os.getenv("MONK_EMBEDDINGS") or DEFAULT_EMBEDDINGS).strip()


@lru_cache(maxsize=4)
def get_chat_model(name: str | None = None, **kwargs: Any):
    """Return a LangChain chat model. Reads `MONK_MODEL` when name is None.

    Reads `MONK_MODEL` from the environment (loaded from `.env`). Only returns
    `FakeMonkChatModel` when explicitly set to `fake`.
    """
    resolved = _resolved_chat_name(name)
    if resolved.strip().lower() in {"fake", "fake-monk", "stub", "monk:fake"}:
        return fake_chat_model(**kwargs)
    return init_chat_model(resolved, **kwargs)


@lru_cache(maxsize=4)
def get_embeddings(name: str | None = None, **kwargs: Any):
    """Return a LangChain embeddings model. Reads `MONK_EMBEDDINGS` when name is None.

    If `MONK_EMBEDDINGS=fake` we return deterministic hashed 1024-dim vectors so
    pgvector ingest + search work without a real embeddings API. Otherwise we
    defer to `init_embeddings`.
    """
    resolved = _resolved_embedding_name(name)
    if is_fake_embeddings(resolved):
        return fake_embeddings(**kwargs)
    return init_embeddings(resolved, **kwargs)


def message_text(content: Any) -> str:
    """Flatten a chat message's ``content`` to plain text.

    Real models (e.g. Bedrock ``gpt-oss-120b``) return ``content`` as a list of
    typed blocks like ``{"type": "reasoning_content", ...}`` and
    ``{"type": "text", "text": "..."}``. We keep only the visible text and drop
    reasoning/thinking blocks. The offline fake model returns a plain string,
    which passes through unchanged.
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                if block.get("type") == "reasoning_content":
                    continue
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "\n".join(parts)
    return str(content)


__all__ = [
    "DEFAULT_EMBEDDINGS",
    "DEFAULT_MODEL",
    "FakeMonkChatModel",
    "FakeMonkEmbeddings",
    "get_chat_model",
    "get_embeddings",
    "message_text",
    "sanitize_bedrock_tool_name",
]
