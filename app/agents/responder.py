from __future__ import annotations

import json
import re
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.llm import get_chat_model
from app.memory.episodic import similar_past_cases
from app.memory.procedural import get_responder_prompt
from app.memory.semantic import recall_user
from app.state import TicketState

_ESCALATION_KEYWORDS = ("refund", "credit", "guarantee", "tomorrow", "by eod", "by end of day")
_PII_PATTERNS: tuple[tuple[str, str], ...] = (
    ("email", r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    ("phone", r"(?:(?:\+?\d{1,3}[-.\s])?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4})"),
)


class ResponderOutput(BaseModel):
    subject: str
    body: str
    recommended_action: Literal["send", "escalate"]
    confidence: float
    risk_flags: list[str] = Field(default_factory=list)


def _format_episodic_block(cases: list[dict]) -> str:
    if not cases:
        return ""
    lines = ["Similar past cases:"]
    for i, case in enumerate(cases, 1):
        lines.append(f"\nExample {i}:")
        lines.append(f"Ticket: {case.get('ticket_text', '')}")
        lines.append(f"Resolution: {case.get('resolution_text', '')}")
    return "\n".join(lines)


def _format_semantic_block(memories: list[dict]) -> str:
    contents = [m["content"] for m in memories if m.get("content")]
    if not contents:
        return ""
    lines = ["What we know about this user:"]
    lines.extend(f"- {c}" for c in contents)
    return "\n".join(lines)


def _build_messages(state: TicketState) -> list[SystemMessage | HumanMessage]:
    style = get_responder_prompt(state["domain"])
    episodic = similar_past_cases(state["raw"].get("body", ""), state["domain"], k=3)
    semantic = recall_user(state["raw"].get("sender", ""), k=3)

    system = style
    episodic_block = _format_episodic_block(episodic)
    if episodic_block:
        system = f"{system}\n\n{episodic_block}"

    user_parts: list[str] = []
    semantic_block = _format_semantic_block(semantic)
    if semantic_block:
        user_parts.append(semantic_block)

    payload = json.dumps(
        {
            "raw": state["raw"],
            "classification": state["classification"],
            "severity": state["severity"],
            "findings": state["findings"],
        },
        ensure_ascii=False,
    )
    user_parts.append(f"Draft a customer-facing response for:\n{payload}")

    return [
        SystemMessage(content=system),
        HumanMessage(content="\n\n".join(user_parts)),
    ]


def _post_process(out: ResponderOutput) -> ResponderOutput:
    flags = list(out.risk_flags)
    body_low = out.body.lower()

    if out.confidence < 0.6:
        flags.append("low_confidence")

    for kw in _ESCALATION_KEYWORDS:
        if kw in body_low:
            flags.append(f"keyword:{kw}")

    for name, pattern in _PII_PATTERNS:
        if re.search(pattern, out.body):
            flags.append(f"pii:{name}")

    deduped: list[str] = []
    seen: set[str] = set()
    for flag in flags:
        if flag not in seen:
            seen.add(flag)
            deduped.append(flag)

    if deduped:
        return out.model_copy(update={"recommended_action": "escalate", "risk_flags": deduped})
    return out


def responder_node(state: TicketState) -> dict:
    structured = get_chat_model().with_structured_output(ResponderOutput)
    out: ResponderOutput = structured.invoke(_build_messages(state))
    out = _post_process(out)

    action = out.recommended_action
    step = (
        f"Responder: drafted response ({action}, confidence={out.confidence:.2f}"
        f"{', flags=' + ','.join(out.risk_flags) if out.risk_flags else ''})"
    )
    return {
        "draft": out.model_dump(),
        "approval": "pending",
        "step_log": state["step_log"] + [step],
    }
