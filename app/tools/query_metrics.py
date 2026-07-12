from __future__ import annotations

from langchain_core.tools import tool

from app.tools._context import get_domain
from app.tools._util import domain_data_path, load_json


@tool
def query_metrics(service: str, metric: str, since: str = "1h") -> dict:
    """Fetch metric snapshot for a service. since is accepted for API parity; mock data is static."""
    domain = get_domain()
    path = domain_data_path(domain, "mock_metrics.json")
    metrics_by_service = load_json(path)
    service_metrics = metrics_by_service.get(service, {})
    snapshot = service_metrics.get(metric)
    if snapshot is None:
        return {
            "service": service,
            "metric": metric,
            "current": None,
            "avg": None,
            "p95": None,
            "trend": "unknown",
        }
    return {
        "service": service,
        "metric": metric,
        "current": snapshot["current"],
        "avg": snapshot["avg"],
        "p95": snapshot["p95"],
        "trend": snapshot["trend"],
    }
