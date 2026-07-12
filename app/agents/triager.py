from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from app.llm import get_chat_model
from app.state import TicketState

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class TriageOutput(BaseModel):
    category: str
    severity: Literal["P1", "P2", "P3", "P4"]
    confidence: float
    rationale: str


@lru_cache(maxsize=8)
def _load_taxonomy(domain: str) -> tuple[tuple[str, ...], list[dict]]:
    path = PROJECT_ROOT / "data" / domain / "taxonomy.yaml"
    with path.open() as f:
        data = yaml.safe_load(f)
    categories: list[dict] = data["categories"]
    names = tuple(c["name"] for c in categories)
    return names, categories


def triager_node(state: TicketState) -> dict:
    domain = state["domain"]
    category_names, categories = _load_taxonomy(domain)
    ticket = json.dumps(state["raw"], ensure_ascii=False)
    taxonomy = "; ".join(f"{c['name']}: {c['description']}" for c in categories)

    # TODO: episodic memory examples
    system = (
        f"You are a {domain} triage analyst.\n"
        f"Available categories: {', '.join(category_names)}\n"
        f"Category details: {taxonomy}."
    )
    user = (
        f"Given this ticket: {ticket}, choose the best category and severity. "
        "Provide a brief rationale. Be conservative on severity."
    )

    structured = get_chat_model().with_structured_output(TriageOutput)
    out: TriageOutput = structured.invoke(
        [SystemMessage(content=system), HumanMessage(content=user)]
    )

    category = out.category
    severity = out.severity
    if category not in category_names:
        category = "unknown"
        severity = "P3"

    return {
        "classification": {
            "category": category,
            "confidence": out.confidence,
            "rationale": out.rationale,
        },
        "severity": severity,
        "step_log": state["step_log"]
        + [f"Triager: {category} / {severity} (confidence={out.confidence:.2f})"],
    }
