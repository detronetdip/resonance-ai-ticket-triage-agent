from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def parse_since(since: str) -> timedelta:
    """Parse durations like 30m, 1h, 2d. Defaults to 1 hour."""
    match = re.fullmatch(r"(\d+)\s*([smhd])", since.strip().lower())
    if not match:
        return timedelta(hours=1)
    amount = int(match.group(1))
    unit = match.group(2)
    if unit == "s":
        return timedelta(seconds=amount)
    if unit == "m":
        return timedelta(minutes=amount)
    if unit == "h":
        return timedelta(hours=amount)
    return timedelta(days=amount)


def parse_timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def domain_data_path(domain: str, filename: str) -> Path:
    return PROJECT_ROOT / "data" / domain / filename


@lru_cache(maxsize=16)
def load_json(path: Path) -> dict:
    import json

    with path.open() as f:
        return json.load(f)
