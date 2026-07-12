"""Procedural memory: versioned responder style prompts per domain."""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROMPTS_DIR = PROJECT_ROOT / "data" / "prompts"

_DEFAULT_PROMPTS: dict[str, str] = {
    "support": (
        "You are a customer support agent. Be empathetic, concise, and professional. "
        "Reference runbook steps when applicable. Never promise refunds or credits "
        "without manager approval."
    ),
    "it-helpdesk": (
        "You are an IT helpdesk agent. Give clear step-by-step instructions. "
        "Assume a non-technical audience unless the ticket suggests otherwise."
    ),
    "oncall": (
        "You are an on-call incident responder. Be direct and action-oriented. "
        "Lead with impact, current status, and next steps. Escalate P1 incidents quickly."
    ),
}


def _prompt_path(domain: str) -> Path:
    return PROMPTS_DIR / f"responder_{domain}.json"


def _load_file(domain: str) -> dict:
    path = _prompt_path(domain)
    if path.exists():
        with path.open() as f:
            return json.load(f)
    default = _DEFAULT_PROMPTS.get(
        domain,
        "You are a helpful support agent. Respond clearly and professionally.",
    )
    return {
        "history": [
            {
                "version": 1,
                "prompt": default,
                "updated_at": datetime.now(UTC).isoformat(),
            }
        ]
    }


def _save_file(domain: str, data: dict) -> None:
    PROMPTS_DIR.mkdir(parents=True, exist_ok=True)
    with _prompt_path(domain).open("w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def get_responder_prompt(domain: str, version: str = "latest") -> str:
    """Return a responder style prompt for the domain."""
    data = _load_file(domain)
    history: list[dict] = data.get("history", [])
    if not history:
        return _DEFAULT_PROMPTS.get(domain, "You are a helpful support agent.")

    if version == "latest":
        return str(history[-1]["prompt"])

    try:
        version_num = int(version)
    except ValueError as exc:
        raise ValueError(f"invalid prompt version: {version!r}") from exc

    for entry in history:
        if entry.get("version") == version_num:
            return str(entry["prompt"])
    raise KeyError(f"prompt version {version_num} not found for domain {domain!r}")


def set_responder_prompt(domain: str, prompt: str) -> int:
    """Append a new prompt version. Returns the new version number."""
    data = _load_file(domain)
    history: list[dict] = data.get("history", [])
    next_version = (history[-1]["version"] if history else 0) + 1
    history.append(
        {
            "version": next_version,
            "prompt": prompt.strip(),
            "updated_at": datetime.now(UTC).isoformat(),
        }
    )
    data["history"] = history
    _save_file(domain, data)
    return next_version
