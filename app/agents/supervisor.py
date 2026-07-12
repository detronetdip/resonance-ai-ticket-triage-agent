from __future__ import annotations

from typing import Literal

from app.state import TicketState

SupervisorRoute = Literal["triager", "investigator", "responder", "hitl", "send", "END"]


def compute_next(state: TicketState) -> SupervisorRoute:
    """Decide the next worker from current ticket state."""
    if state["classification"] is None:
        return "triager"
    if state["findings"] == []:
        return "investigator"
    if state["draft"] is None:
        return "responder"
    if state["approval"] == "pending":
        return "hitl"
    if state["approval"] in ("approved", "edited") and not state["sent"]:
        return "send"
    return "END"


def supervisor_node(state: TicketState) -> dict:
    nxt = compute_next(state)
    return {
        "next": nxt,
        "step_log": state["step_log"] + [f"Supervisor: routing to {nxt}"],
    }
