"""The tool-contract wrapper.

Design question this module answers: how does a model earn the right to act on
real data? Implemented answer — every tool passes through one chokepoint that:

  1. validates inputs (FastMCP enforces the typed signature; we add domain checks),
  2. attaches source-freshness info for every dataset the tool read,
  3. writes an audit entry for the call — success OR failure,
  4. returns errors as structured data instead of raising, so the model can
     recover and explain rather than dead-end.
"""
from __future__ import annotations

import functools
import time
from collections.abc import Callable
from typing import Any

from . import audit


def tool_contract(fn: Callable[..., dict]) -> Callable[..., dict]:
    """Wrap a tool implementation in freshness + audit + structured-error handling.

    Tool implementations return {"data": ..., "sources": [FreshnessInfo, ...]}.
    The wrapper flattens that into the response envelope every tool shares.
    """

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> dict:
        started = time.perf_counter()
        try:
            result = fn(*args, **kwargs)
            sources = [s.to_dict() for s in result.pop("sources", [])]
            duration = (time.perf_counter() - started) * 1000
            call_id = audit.record(fn.__name__, kwargs, "ok", duration, sources)
            return {
                "ok": True,
                "call_id": call_id,
                "data": result.get("data"),
                "sources": sources,
                "stale_sources": any(s["stale"] for s in sources),
            }
        except Exception as exc:  # noqa: BLE001 — the contract is: never raise to the model
            duration = (time.perf_counter() - started) * 1000
            call_id = audit.record(fn.__name__, kwargs, f"error:{type(exc).__name__}", duration, [])
            return {
                "ok": False,
                "call_id": call_id,
                "error": str(exc),
                "error_type": type(exc).__name__,
                "recovery_hint": "Check the arguments against the tool description and retry, "
                "or report the failure to the user plainly.",
            }

    return wrapper
