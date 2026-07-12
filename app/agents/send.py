"""Send node: deliver an approved / edited draft via the mock send_response tool."""
from __future__ import annotations

from app.state import TicketState
from app.tools.send_response import send_response


def send_node(state: TicketState) -> dict:
    if state["approval"] not in ("approved", "edited"):
        return {
            "step_log": state["step_log"]
            + [f"Send: skipped (approval={state['approval']})"],
        }

    draft = state["draft"] or {}
    result = send_response.invoke(
        {
            "ticket_id": state["ticket_id"],
            "subject": draft.get("subject", ""),
            "body": draft.get("body", ""),
            "recipient": state["raw"].get("sender", ""),
        }
    )
    outbound_id = result.get("outbound_id", "?") if isinstance(result, dict) else "?"
    return {
        "sent": True,
        "step_log": state["step_log"] + [f"Send: response sent ({outbound_id})"],
    }
