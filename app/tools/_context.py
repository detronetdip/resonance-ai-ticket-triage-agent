from __future__ import annotations

from contextvars import ContextVar

_domain: ContextVar[str] = ContextVar("domain", default="support")


def get_domain() -> str:
    return _domain.get()


def set_domain(domain: str) -> None:
    _domain.set(domain)
