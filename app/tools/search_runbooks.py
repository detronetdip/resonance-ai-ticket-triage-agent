from __future__ import annotations

from langchain_core.tools import tool

from app.tools._context import get_domain
from app.tools.search_local_docs import search_local_docs


@tool
def search_runbooks(query: str, k: int = 3) -> list[dict]:
    """Search domain runbooks for troubleshooting steps relevant to a query."""
    domain = get_domain()
    table = "runbooks_" + domain.replace("-", "_")
    return search_local_docs.invoke({"query": query, "k": k, "table": table})
