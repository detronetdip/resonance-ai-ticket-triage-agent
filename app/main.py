"""FastAPI approval API + HTMX UI for human-in-the-loop ticket triage.

- POST /ingest            {ticket, domain} -> {thread_id}; starts graph in background
- GET  /pending           list of paused HITL threads + interrupt payloads
- POST /approve/{tid}     {action, edited_body?} resumes the graph
- GET  /                  serves app/ui/approval.html
"""
from __future__ import annotations

import json
import os
import secrets
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import boto3
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

UI_DIR = Path(__file__).parent / "ui"
AGENTCORE_RUNTIME_ARN = os.getenv("AGENTCORE_RUNTIME_ARN", "").strip()
APP_USERNAME = os.getenv("APP_USERNAME", "admin")
APP_PASSWORD = os.getenv("APP_PASSWORD", "")


def _authenticate(credentials: HTTPBasicCredentials | None = Depends(HTTPBasic(auto_error=False))):
    if not APP_PASSWORD:
        return
    valid = credentials is not None and secrets.compare_digest(
        f"{credentials.username}:{credentials.password}",
        f"{APP_USERNAME}:{APP_PASSWORD}",
    )
    if not valid:
        raise HTTPException(
            status_code=401,
            detail="authentication required",
            headers={"WWW-Authenticate": "Basic"},
        )


app = FastAPI(title="Monk Ticket Triage", dependencies=[Depends(_authenticate)])
app.mount("/static", StaticFiles(directory=str(UI_DIR)), name="static")

# ponytail: in-memory queue is enough for the demo; use DynamoDB before scaling past one instance.
_PENDING: dict[str, dict] = {}
_ERRORS: dict[str, str] = {}


class IngestRequest(BaseModel):
    ticket: dict[str, Any]
    domain: Literal["support", "it-helpdesk", "oncall"] = "support"


class ApproveRequest(BaseModel):
    action: Literal["approve", "edit", "reject"]
    edited_body: str | None = Field(default=None)


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def _initial_state(thread_id: str, ticket: dict, domain: str) -> dict:
    ticket_id = str(ticket.get("id") or ticket.get("ticket_id") or f"T-{thread_id[:8]}")
    return {
        "ticket_id": ticket_id,
        "raw": ticket,
        "domain": domain,
        "classification": None,
        "severity": None,
        "findings": [],
        "draft": None,
        "approval": "pending",
        "sent": False,
        "step_log": [],
    }


def _invoke_agentcore(thread_id: str, payload: dict) -> dict:
    client = boto3.client("bedrock-agentcore")
    response = client.invoke_agent_runtime(
        agentRuntimeArn=AGENTCORE_RUNTIME_ARN,
        runtimeSessionId=thread_id,
        payload=json.dumps(payload).encode(),
    )
    last: dict = {}
    for raw in response["response"].iter_lines():
        if not raw:
            continue
        line = raw.decode("utf-8")
        if line.startswith("data: "):
            line = line[6:]
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            last = value
    return last


def _run_remote(thread_id: str, ticket: dict, domain: str) -> None:
    try:
        result = _invoke_agentcore(thread_id, _initial_state(thread_id, ticket, domain))
        if result.get("type") == "pending":
            _PENDING[thread_id] = result["payload"]
        else:
            _ERRORS[thread_id] = f"unexpected AgentCore response: {result}"
    except Exception as exc:
        _ERRORS[thread_id] = str(exc)


def _run_local(thread_id: str, ticket: dict, domain: str) -> None:
    from app.graph import build_graph, initial_state

    graph = build_graph()
    ticket_id = str(ticket.get("id") or ticket.get("ticket_id") or f"T-{thread_id[:8]}")
    graph.invoke(initial_state(ticket_id, ticket, domain), config=_config(thread_id))  # type: ignore[arg-type]


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(str(UI_DIR / "approval.html"))


@app.post("/ingest")
async def ingest(req: IngestRequest, background_tasks: BackgroundTasks) -> dict:
    thread_id = str(uuid4())
    runner = _run_remote if AGENTCORE_RUNTIME_ARN else _run_local
    background_tasks.add_task(runner, thread_id, req.ticket, req.domain)
    return {"thread_id": thread_id, "status": "started"}


@app.get("/pending")
async def pending() -> dict:
    if AGENTCORE_RUNTIME_ARN:
        return {
            "pending": [
                {"thread_id": thread_id, "payload": payload}
                for thread_id, payload in sorted(_PENDING.items())
            ],
            "errors": _ERRORS,
        }

    from app.graph import build_graph

    graph = build_graph()
    items = []
    for checkpoint in graph.checkpointer.list(None):
        thread_id = checkpoint.config["configurable"]["thread_id"]
        snapshot = graph.get_state(_config(thread_id))
        for task in snapshot.tasks or ():
            for intr in getattr(task, "interrupts", ()) or ():
                if isinstance(intr.value, dict):
                    items.append({"thread_id": thread_id, "payload": intr.value})
                    break
    return {"pending": items}


@app.post("/approve/{thread_id}")
async def approve(thread_id: str, req: ApproveRequest) -> dict:
    if AGENTCORE_RUNTIME_ARN:
        if thread_id not in _PENDING:
            raise HTTPException(status_code=404, detail="unknown or completed thread_id")
        result = _invoke_agentcore(
            thread_id,
            {"resume": {"action": req.action, "edited_body": req.edited_body}},
        )
        _PENDING.pop(thread_id, None)
        return {"thread_id": thread_id, "status": "resumed", **result}

    from app.graph import build_graph
    from langgraph.types import Command

    graph = build_graph()
    snapshot = graph.get_state(_config(thread_id))
    if not any(getattr(task, "interrupts", ()) for task in snapshot.tasks or ()):
        raise HTTPException(status_code=409, detail="thread is not waiting for approval")

    payload = {"action": req.action, "edited_body": req.edited_body}
    out = graph.invoke(Command(resume=payload), config=_config(thread_id))
    return {
        "thread_id": thread_id,
        "status": "resumed",
        "approval": (out or {}).get("approval"),
        "sent": (out or {}).get("sent", False),
    }
