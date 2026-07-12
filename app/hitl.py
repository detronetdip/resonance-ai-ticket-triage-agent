"""Human-in-the-loop approval node using LangGraph interrupt/resume."""
from __future__ import annotations

from typing import Any, Literal

from langgraph.types import interrupt

from app.state import TicketState

HitlAction = Literal["approve", "edit", "reject"]


def hitl_node(state: TicketState) -> dict:
    """Pause for human review; resume with approve / edit / reject."""
    payload: dict[str, Any] = interrupt(
        {
            "draft": state["draft"],
            "classification": state["classification"],
            "severity": state["severity"],
            "findings": state["findings"],
            "raw": state["raw"],
        }
    )

    action: HitlAction = payload.get("action", "reject")  # type: ignore[assignment]
    draft = dict(state["draft"] or {})

    if action == "approve":
        approval = "approved"
        log = "HITL: approved"
    elif action == "edit":
        approval = "edited"
        edited_body = payload.get("edited_body")
        if edited_body is not None:
            draft["body"] = edited_body
        log = "HITL: edited and approved"
    else:
        approval = "rejected"
        log = "HITL: rejected"

    return {
        "approval": approval,
        "draft": draft,
        "step_log": state["step_log"] + [log],
    }
