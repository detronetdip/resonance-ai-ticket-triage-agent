from __future__ import annotations

from typing import Literal, TypedDict


class TicketState(TypedDict):
    ticket_id: str
    raw: dict  # incoming ticket: subject, body, sender, attachments
    domain: Literal["support", "it-helpdesk", "oncall"]
    classification: dict | None  # filled by Triager
    severity: Literal["P1", "P2", "P3", "P4"] | None
    findings: list[dict]
    draft: dict | None
    approval: Literal["pending", "approved", "edited", "rejected"]
    sent: bool
    step_log: list[str]
