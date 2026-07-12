from __future__ import annotations

import json
from functools import lru_cache

from langchain_core.tools import tool

from app.tools._context import get_domain
from app.tools._util import domain_data_path


@lru_cache(maxsize=16)
def _load_historical(domain: str) -> list[dict]:
    path = domain_data_path(domain, "historical_tickets.jsonl")
    tickets: list[dict] = []
    with path.open() as f:
        for line in f:
            line = line.strip()
            if line:
                tickets.append(json.loads(line))
    return tickets


@tool
def get_ticket_history(user_id: str, k: int = 5) -> list[dict]:
    """Return the last k historical tickets for a user."""
    domain = get_domain()
    matches = [
        ticket
        for ticket in _load_historical(domain)
        if ticket.get("user_id") == user_id or ticket.get("sender") == user_id
    ]
    return matches[-k:]
