"""AWS Bedrock AgentCore entrypoint for monk-ticket-triage."""
from __future__ import annotations

import os
from contextlib import ExitStack

from bedrock_agentcore import BedrockAgentCoreApp

app = BedrockAgentCoreApp()
_graph = None
_stack = ExitStack()


def _get_graph():
    """Build once so in-memory HITL checkpoints survive session resumes."""
    global _graph
    if _graph is not None:
        return _graph

    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.store.memory import InMemoryStore

    from app.graph import build_graph_with_backends

    dsn = os.environ.get("POSTGRES_DSN", "").strip()
    if not dsn:
        _graph = build_graph_with_backends(MemorySaver(), InMemoryStore())
    else:
        from langgraph.checkpoint.postgres import PostgresSaver
        from langgraph.store.postgres import PostgresStore

        saver = _stack.enter_context(PostgresSaver.from_conn_string(dsn))
        store = _stack.enter_context(PostgresStore.from_conn_string(dsn))
        saver.setup()
        store.setup()
        _graph = build_graph_with_backends(saver, store)
    return _graph


def _interrupt_payload(snapshot):
    for task in snapshot.tasks or ():
        for intr in getattr(task, "interrupts", ()) or ():
            if isinstance(intr.value, dict):
                return intr.value
    return None


@app.entrypoint
async def handler(payload, context):
    from langgraph.types import Command

    graph = _get_graph()
    session_id = getattr(context, "session_id", None) or "default"
    config = {"configurable": {"thread_id": session_id}}
    graph_input = Command(resume=payload["resume"]) if "resume" in payload else payload
    result = await graph.ainvoke(graph_input, config=config)
    snapshot = await graph.aget_state(config)
    pending = _interrupt_payload(snapshot)

    if pending:
        yield {"type": "pending", "payload": pending}
    else:
        yield {
            "type": "complete",
            "approval": result.get("approval"),
            "sent": result.get("sent", False),
            "step_log": result.get("step_log", []),
        }


if __name__ == "__main__":
    app.run()
