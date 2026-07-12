"""Monk Technologies - Autonomous Ticket Triage (Project 2).

Loads `.env` on import so `MONK_MODEL`, `MONK_EMBEDDINGS`, `POSTGRES_DSN`, etc.
resolve when running via `python -m` or tests. Checks this project's `.env`
first, then falls back to the shared bootcamp env in `../starter-repo/.env`.
Existing shell environment variables take precedence (dotenv `override=False`).
"""
from __future__ import annotations

from pathlib import Path

try:
    from dotenv import load_dotenv

    _project_root = Path(__file__).resolve().parent.parent
    _starter_env = _project_root.parent / "starter-repo" / ".env"
    _local_env = _project_root / ".env"

    if _starter_env.exists():
        load_dotenv(_starter_env, override=False)
    if _local_env.exists():
        load_dotenv(_local_env, override=True)
except Exception:
    pass
