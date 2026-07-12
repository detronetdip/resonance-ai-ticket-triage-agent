"""Mock outbound response sender — logs to a local JSONL file."""
from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from langchain_core.tools import tool

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SENT_LOG = (
    Path("/tmp/sent_responses.jsonl")
    if os.getenv("BEDROCK_AGENTCORE_MEMORY_ID")
    else PROJECT_ROOT / "data" / "sent_responses.jsonl"
)
SENT_LOG = Path(os.getenv("SENT_RESPONSES_PATH", DEFAULT_SENT_LOG))


@tool
def send_response(ticket_id: str, subject: str, body: str, recipient: str) -> dict:
    """Send a drafted response to the customer. Returns a fake outbound ticket id."""
    outbound_id = f"OUT-{uuid4().hex[:8].upper()}"
    record = {
        "outbound_id": outbound_id,
        "ticket_id": ticket_id,
        "recipient": recipient,
        "subject": subject,
        "body": body,
        "sent_at": datetime.now(UTC).isoformat(),
    }
    SENT_LOG.parent.mkdir(parents=True, exist_ok=True)
    with SENT_LOG.open("a") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return {"outbound_id": outbound_id, "status": "sent"}
