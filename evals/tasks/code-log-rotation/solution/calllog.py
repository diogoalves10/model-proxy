"""One JSON line per LLM call in logs/calls.jsonl (pure logic, no LiteLLM).

Only metadata is logged: never message content, headers or keys.
Rotation keeps numbered backups (.1 newest ... .N oldest); backups=0
truncates instead of renaming. Rotation never loses a record and never
raises: a failed rename abandons the rotation and the record is still
written. Sizes are counted in UTF-8 bytes.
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
    """Builds the JSONL record from LiteLLM's standard_logging_object."""
    info = payload.get("error_information") or {}
    hidden = payload.get("hidden_params") or {}
    model_group = payload.get("model_group")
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
        "fallback": bool(model_group and context.get("alias") and model_group != context["alias"]),
        "error_class": info.get("error_class") or (type(error).__name__ if error is not None else None),
        "error": short_error(info.get("error_message") or payload.get("error_str") or error),
        "model_id": payload.get("model_id"),
        "api_base": payload.get("api_base"),
        "retries": hidden.get("retry_count") if isinstance(hidden.get("retry_count"), int) else None,
    }
    return {key: value for key, value in record.items() if value is not None}


class CallLogger:
    """Appends records as JSON lines, rotating through numbered backups.

    ``backups`` is how many numbered backup files are kept (.1 newest).
    The default of 1 keeps the historical single-backup behaviour.
    backups=0 truncates the log instead of renaming it.
    """

    def __init__(self, path: Path | str = LOG_FILE, max_bytes: int = MAX_BYTES, backups: int = 1) -> None:
        self.path = Path(path)
        self.max_bytes = max_bytes
        self.backups = max(0, int(backups))
        self._lock = threading.Lock()

    def _backup(self, index: int) -> Path:
        return self.path.with_name(f"{self.path.name}.{index}")

    def _rotate(self) -> None:
        """Move the current log into the backup chain. Never raises.

        The caller still writes the new record afterwards, whatever
        happened here: a failed rename must not lose the record.
        """
        try:
            if self.backups == 0:
                self.path.write_bytes(b"")
                return
            oldest = self._backup(self.backups)
            try:
                oldest.unlink(missing_ok=True)
            except OSError:
                pass
            for index in range(self.backups - 1, 0, -1):
                src = self._backup(index)
                if src.exists():
                    os.replace(src, self._backup(index + 1))
            os.replace(self.path, self._backup(1))
        except OSError:
            pass

    def append(self, record: dict[str, Any]) -> None:
        line = json.dumps(record, ensure_ascii=False, default=str) + "\n"
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            try:
                size = self.path.stat().st_size if self.path.exists() else 0
                if size > 0 and size + len(line.encode("utf-8")) > self.max_bytes:
                    self._rotate()
            except OSError:
                pass  # logging must never break a request
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line)
