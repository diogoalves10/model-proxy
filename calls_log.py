"""One JSON line per LLM call in logs/calls.jsonl (pure logic, no LiteLLM).

Used by `opencode_session.py` to record what the proxy did on each call: which
alias the client asked for, where it was routed (@offpeak), the deployment that
answered, fallbacks, latency, tokens and errors. External tooling can join these
records to OpenCode sessions by `session` (the `x-opencode-session` id).

For an `auto` call the record also carries `auto_tier`, `auto_rule` and
`auto_source` (the tier and rule picked, and whether the optional Jev
classifier or the rules picked it); other records omit them.

Only metadata is logged: never message content, headers or keys.
Rotation: at 10 MB the file becomes calls.jsonl.1 (one backup, overwritten).
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LOG_FILE = Path(__file__).resolve().parent / "logs" / "calls.jsonl"
MAX_BYTES = 10 * 1024 * 1024
ERROR_LIMIT = 300


def short_error(message: Any, limit: int = ERROR_LIMIT) -> str | None:
    """One-line, bounded error message; no tracebacks or request bodies."""
    if not message:
        return None
    text = " ".join(str(message).split())
    return text[:limit]


def _iso(epoch: Any) -> str | None:
    try:
        return datetime.fromtimestamp(float(epoch), tz=timezone.utc).isoformat(timespec="milliseconds")
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def _usage(payload: dict[str, Any]) -> dict[str, int] | None:
    """Token counters, only when at least one is a positive number."""
    out = {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        value = payload.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        out[key] = int(value)
    return out or None


def build_record(
    payload: dict[str, Any],
    context: dict[str, Any],
    status: str,
    error: Any = None,
    start_time: Any = None,
    end_time: Any = None,
) -> dict[str, Any]:
    """Builds the JSONL record from LiteLLM's standard_logging_object.

    `context` is what the pre-call hook stored: the alias as requested by the
    client, the routed model and the OpenCode session id.
    """
    info = payload.get("error_information") or {}
    hidden = payload.get("hidden_params") or {}
    model_group = payload.get("model_group")
    # `fallback` marks "the requested alias was not the answering group". For
    # an `auto` call the request itself is rewritten to a tier by the hook, so
    # compare against the routed tier instead of the alias.
    if context.get("alias") == "auto":
        compare = context.get("routed")
    else:
        compare = context.get("alias")
    record: dict[str, Any] = {
        "start": _iso(start_time if start_time is not None else payload.get("startTime")),
        "end": _iso(end_time if end_time is not None else payload.get("endTime")),
        "session": context.get("session"),
        "alias": context.get("alias"),
        "routed": context.get("routed"),
        "model_group": model_group if isinstance(model_group, str) else None,
        "model": payload.get("model"),
        "provider": payload.get("custom_llm_provider"),
        "status": status,
        "latency_ms": round(float(payload["response_time"]) * 1000) if isinstance(payload.get("response_time"), (int, float)) else None,
        "tokens": _usage(payload),
        "cost": payload.get("response_cost") if isinstance(payload.get("response_cost"), (int, float)) else None,
        "stream": payload.get("stream"),
        "call_id": payload.get("litellm_call_id"),
        "trace_id": payload.get("trace_id"),
        "offpeak": any(isinstance(v, str) and v.endswith("@offpeak") for v in (context.get("routed"), model_group)),
        "fallback": bool(model_group and compare and model_group != compare),
        "auto_tier": context.get("auto_tier"),
        "auto_rule": context.get("auto_rule"),
        "auto_source": context.get("auto_source") if context.get("auto_source") in ("rules", "jev") else None,
        "error_class": info.get("error_class") or (type(error).__name__ if error is not None else None),
        "error": short_error(info.get("error_message") or payload.get("error_str") or error),
        "model_id": payload.get("model_id"),
        "api_base": payload.get("api_base"),
        "retries": hidden.get("retry_count") if isinstance(hidden.get("retry_count"), int) else None,
    }
    return {key: value for key, value in record.items() if value is not None}


class CallLogger:
    """Appends records as JSON lines, rotating the file once it passes 10 MB."""

    def __init__(self, path: Path | str = LOG_FILE, max_bytes: int = MAX_BYTES) -> None:
        self.path = Path(path)
        self.max_bytes = max_bytes
        self._lock = threading.Lock()

    def append(self, record: dict[str, Any]) -> None:
        line = json.dumps(record, ensure_ascii=False, default=str) + "\n"
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            try:
                if self.path.exists() and self.path.stat().st_size + len(line.encode("utf-8")) > self.max_bytes:
                    os.replace(self.path, self.path.with_name(self.path.name + ".1"))
            except OSError:
                pass  # logging must never break a request
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line)
