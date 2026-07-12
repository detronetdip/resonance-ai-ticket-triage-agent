from __future__ import annotations

from langchain_core.tools import tool

from app.tools._context import get_domain
from app.tools._util import domain_data_path, load_json, parse_since, parse_timestamp


@tool
def query_logs(service: str, since: str = "1h") -> list[dict]:
    """Fetch recent log lines for a service. Use to investigate errors or warnings."""
    domain = get_domain()
    path = domain_data_path(domain, "mock_logs.json")
    logs_by_service = load_json(path)
    entries = logs_by_service.get(service, [])

    window = parse_since(since)
    if not entries:
        return []
    latest = max(parse_timestamp(entry["timestamp"]) for entry in entries)
    cutoff = latest - window
    return [
        entry
        for entry in entries
        if parse_timestamp(entry["timestamp"]) >= cutoff
    ]
