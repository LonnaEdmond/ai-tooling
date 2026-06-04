"""Per-call audit logging.

Every tool invocation is appended as one JSON line: tool name, arguments,
duration, status, and the freshness of every source it touched. The log is the
answer to "what did the model actually do?" — no call goes unrecorded.
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

LOG_DIR = Path(__file__).resolve().parents[2] / "logs"
LOG_FILE = LOG_DIR / "audit.jsonl"


def record(tool: str, args: dict, status: str, duration_ms: float, sources: list[dict]) -> str:
    """Append one audit entry; returns the call id stamped on the response."""
    LOG_DIR.mkdir(exist_ok=True)
    call_id = uuid.uuid4().hex[:12]
    entry = {
        "call_id": call_id,
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "tool": tool,
        "args": args,
        "status": status,
        "duration_ms": round(duration_ms, 2),
        "sources": sources,
    }
    with open(LOG_FILE, "a") as f:
        f.write(json.dumps(entry) + "\n")
    return call_id
