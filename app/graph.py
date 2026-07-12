"""Ticket triage graph: supervisor routes among triager, investigator, responder, hitl, send."""
from __future__ import annotations

import sqlite3
from functools import lru_cache
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.store.base import BaseStore
from langgraph.types import Command

from app.agents.investigator import investigator_node
from app.agents.responder import responder_node
from app.agents.send import send_node
from app.agents.supervisor import compute_next, supervisor_node
from app.agents.triager import triager_node
from app.hitl import hitl_node
from app.state import TicketState

CHECKPOINT_DB = "checkpoints.sqlite"


def _build(checkpointer: Any, store: BaseStore | None = None):
    builder = StateGraph(TicketState)

    builder.add_node("supervisor", supervisor_node)
    builder.add_node("triager", triager_node)
    builder.add_node("investigator", investigator_node)
    builder.add_node("responder", responder_node)
    builder.add_node("hitl", hitl_node)
    builder.add_node("send", send_node)

    builder.add_edge(START, "supervisor")
    builder.add_conditional_edges(
        "supervisor",
        compute_next,
        {
            "triager": "triager",
            "investigator": "investigator",
            "responder": "responder",
            "hitl": "hitl",
            "send": "send",
            "END": END,
        },
    )

    for worker in ("triager", "investigator", "responder", "hitl", "send"):
        builder.add_edge(worker, "supervisor")

    return builder.compile(checkpointer=checkpointer, store=store)


@lru_cache(maxsize=1)
def build_graph():
    """Dev-mode graph with a local SqliteSaver checkpointer."""
    conn = sqlite3.connect(CHECKPOINT_DB, check_same_thread=False)
    return _build(SqliteSaver(conn))


def build_graph_with_backends(saver: Any, store: BaseStore | None = None):
    """Build the graph with explicit checkpoint + memory backends (deploy / tests)."""
    return _build(saver, store)


def initial_state(ticket_id: str, raw: dict, domain: TicketState["domain"]) -> TicketState:
    return {
        "ticket_id": ticket_id,
        "raw": raw,
        "domain": domain,
        "classification": None,
        "severity": None,
        "findings": [],
        "draft": None,
        "approval": "pending",
        "sent": False,
        "step_log": [],
    }


if __name__ == "__main__":
    sample_ticket = {
        "subject": "Cannot log in after password reset",
        "body": "I reset my password but MFA keeps looping.",
        "sender": "alex@example.com",
        "attachments": [],
    }

    graph = build_graph()
    config = {"configurable": {"thread_id": "demo-hitl-1"}}
    out = graph.invoke(initial_state("T-001", sample_ticket, "support"), config=config)

    # First invoke pauses at HITL; resume with an auto-approve for the CLI demo.
    snapshot = graph.get_state(config)
    if "hitl" in (snapshot.next or ()):
        print("Paused for HITL. Resuming with approve...")
        out = graph.invoke(
            Command(resume={"action": "approve", "edited_body": None}),
            config=config,
        )

    print("Routing steps:")
    for line in (out or {}).get("step_log", []):
        print(f"  {line}")

    print(f"\nFinal: sent={out.get('sent')}, approval={out.get('approval')}")
