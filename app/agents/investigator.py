from __future__ import annotations

import json
import re
from typing import Any, cast

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app.llm import get_chat_model, message_text, sanitize_bedrock_tool_name
from app.state import TicketState
from app.tools import (
    get_ticket_history,
    query_logs,
    query_metrics,
    search_runbooks,
    set_domain,
)

MAX_TOOL_CALLS = 8

_TOOLS = [query_logs, query_metrics, search_runbooks, get_ticket_history]
_TOOLS_BY_NAME = {t.name: t for t in _TOOLS}

_SYSTEM = (
    "You are an investigator. Given a classified ticket, gather enough context to write "
    "an informed response. Use tools to fetch logs, metrics, runbooks, and the user's "
    "ticket history. Stop calling tools when you can clearly explain what happened and "
    "what should be done. Budget: 8 tool calls max."
)

_SUMMARY_PROMPT = (
    "Based on the tool results above, output ONLY a JSON list of findings. Each item must "
    'be {"claim": str, "source": str, "tool": str}. Include only claims grounded in tool output.'
)


def _truncate_args(args: dict[str, Any], limit: int = 60) -> str:
    return json.dumps(args, ensure_ascii=False)[:limit]


def _parse_findings(content: str) -> list[dict]:
    text = content.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    if not text.startswith("["):
        bracket = re.search(r"\[.*\]", text, re.DOTALL)
        if bracket:
            text = bracket.group(0)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return []
    if isinstance(data, list):
        return [
            {"claim": d.get("claim", ""), "source": d.get("source", ""), "tool": d.get("tool", "")}
            for d in data
            if isinstance(d, dict) and d.get("claim")
        ]
    if isinstance(data, dict) and isinstance(data.get("findings"), list):
        return [
            {"claim": d.get("claim", ""), "source": d.get("source", ""), "tool": d.get("tool", "")}
            for d in data["findings"]
            if isinstance(d, dict) and d.get("claim")
        ]
    return []


def _resolve_tool_name(name: str) -> str:
    if name in _TOOLS_BY_NAME:
        return name
    cleaned = sanitize_bedrock_tool_name(name)
    if cleaned in _TOOLS_BY_NAME:
        return cleaned
    low = cleaned.lower()
    for tool_name in _TOOLS_BY_NAME:
        if tool_name in low or low in tool_name:
            return tool_name
    return cleaned


def _sanitize_ai_tool_calls(ai: AIMessage) -> AIMessage:
    tool_calls = [{**tc, "name": _resolve_tool_name(tc["name"])} for tc in (ai.tool_calls or [])]
    content = ai.content
    if isinstance(content, list):
        fixed_blocks: list[Any] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                fixed_blocks.append({**block, "name": _resolve_tool_name(str(block.get("name", "")))})
            else:
                fixed_blocks.append(block)
        content = fixed_blocks
    if tool_calls == (ai.tool_calls or []) and content is ai.content:
        return ai
    return AIMessage(content=content, tool_calls=tool_calls, id=ai.id)


def _sanitize_messages(messages: list[Any]) -> list[Any]:
    out: list[Any] = []
    for m in messages:
        if isinstance(m, AIMessage):
            out.append(_sanitize_ai_tool_calls(m))
        elif isinstance(m, ToolMessage):
            out.append(
                ToolMessage(
                    content=m.content,
                    tool_call_id=m.tool_call_id,
                    name=_resolve_tool_name(m.name or ""),
                )
            )
        else:
            out.append(m)
    return out


def _extract_source(tool_name: str, data: Any) -> str:
    if tool_name == "search_runbooks" and isinstance(data, list) and data:
        first = data[0]
        if isinstance(first, dict):
            return str(first.get("source_url") or first.get("text", ""))[:200]
    if tool_name == "query_logs" and isinstance(data, list) and data:
        first = data[0]
        if isinstance(first, dict):
            return str(first.get("timestamp") or first.get("message", ""))[:200]
    if tool_name == "query_metrics" and isinstance(data, dict):
        return json.dumps(
            {k: data[k] for k in ("service", "metric", "current", "trend") if k in data},
            ensure_ascii=False,
        )[:200]
    if tool_name == "get_ticket_history" and isinstance(data, list) and data:
        last = data[-1]
        if isinstance(last, dict):
            return str(last.get("id") or last.get("subject", ""))[:200]
    if isinstance(data, str):
        return data[:200]
    return json.dumps(data, ensure_ascii=False)[:200]


def _extract_claim(tool_name: str, data: Any) -> str:
    if tool_name == "query_logs" and isinstance(data, list):
        errors = [e for e in data if isinstance(e, dict) and e.get("level") == "ERROR"]
        if errors:
            return str(errors[-1].get("message", "Error entries found in service logs."))
        if data and isinstance(data[-1], dict):
            return str(data[-1].get("message", "Recent log lines retrieved."))
    if tool_name == "search_runbooks" and isinstance(data, list) and data:
        first = data[0]
        if isinstance(first, dict):
            return str(first.get("text", "Relevant runbook content found."))[:240]
    if tool_name == "query_metrics" and isinstance(data, dict):
        metric = data.get("metric", "metric")
        current = data.get("current")
        trend = data.get("trend", "unknown")
        return f"{metric} is {current} with trend {trend}."
    if tool_name == "get_ticket_history" and isinstance(data, list):
        return f"User has {len(data)} prior ticket(s) on record."
    return f"{tool_name} returned investigation context."


def _fallback_findings_from_tools(messages: list[Any]) -> list[dict]:
    findings: list[dict] = []
    for m in messages:
        if not isinstance(m, ToolMessage):
            continue
        content = m.content if isinstance(m.content, str) else json.dumps(m.content)
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            data = content
        name = m.name or "unknown"
        findings.append(
            {
                "claim": _extract_claim(name, data),
                "source": _extract_source(name, data),
                "tool": name,
            }
        )
    return findings


def _ticket_context(state: TicketState) -> str:
    return json.dumps(
        {
            "ticket": state["raw"],
            "classification": state["classification"],
            "severity": state["severity"],
        },
        ensure_ascii=False,
    )


def investigator_node(state: TicketState) -> dict:
    set_domain(state["domain"])
    step_log = list(state["step_log"])
    messages: list[Any] = [
        SystemMessage(content=_SYSTEM),
        HumanMessage(content=_ticket_context(state)),
    ]

    model = get_chat_model().bind_tools(_TOOLS)
    tool_calls_used = 0

    for _ in range(MAX_TOOL_CALLS):
        ai = cast(AIMessage, model.invoke(_sanitize_messages(messages)))
        ai = _sanitize_ai_tool_calls(ai)
        messages.append(ai)
        if not ai.tool_calls:
            break
        for tc in ai.tool_calls:
            if tool_calls_used >= MAX_TOOL_CALLS:
                break
            name = _resolve_tool_name(tc["name"])
            args = tc["args"]
            step_log.append(f"Investigator: {name}({_truncate_args(args)})")
            tool = _TOOLS_BY_NAME.get(name)
            try:
                result = tool.invoke(args) if tool else f"unknown tool {name}"
            except Exception as exc:
                result = f"tool error: {exc}"
            messages.append(
                ToolMessage(
                    content=json.dumps(result) if not isinstance(result, str) else result,
                    tool_call_id=tc["id"],
                    name=name,
                )
            )
            tool_calls_used += 1

    summary_messages = [*messages, HumanMessage(content=_SUMMARY_PROMPT)]
    answer = cast(AIMessage, get_chat_model().invoke(_sanitize_messages(summary_messages)))
    parsed = _parse_findings(message_text(answer.content))
    if not parsed:
        parsed = _fallback_findings_from_tools(messages)

    step_log.append(f"Investigator: {len(parsed)} findings")
    return {"findings": parsed, "step_log": step_log}
