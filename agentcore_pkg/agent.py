"""Minimal AgentCore smoke entrypoint — no LangGraph/numpy, starts within 30s."""
from __future__ import annotations

from bedrock_agentcore import BedrockAgentCoreApp

app = BedrockAgentCoreApp()


@app.entrypoint
def handler(payload, context):
    return {
        "ok": True,
        "message": "monk_ticket_triage AgentCore runtime is healthy",
        "session_id": getattr(context, "session_id", None),
        "received_keys": sorted(payload.keys()) if isinstance(payload, dict) else [],
    }


if __name__ == "__main__":
    app.run()
