"""LiteLLM hook: adds the headers OpenCode Go requires.

Go rejects requests without `x-opencode-session` (MissingSessionID error) and
asks for its own user agent. The session id must be stable per conversation:

1. the client sends `x-opencode-session` or `x-session-id`: use that;
2. Claude Code sends `x-claude-code-session-id`: use that;
3. otherwise: hash of the system prompt + first user message, which does not
   change across the turns of the same conversation.

Wired in config.yaml under `litellm_settings.callbacks`.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from litellm.integrations.custom_logger import CustomLogger

from calls_log import CallLogger, build_record
from routing import load_routing, route
from tools_log import ToolSetTracker, format_tools_line, tool_names

USER_AGENT = "model-proxy/0.1 (litellm)"
SESSION_HEADERS = ("x-opencode-session", "x-session-id", "x-claude-code-session-id")
# Where the pre-call hook stores the alias and session for the success/failure
# hooks. LiteLLM carries `metadata` through to model_call_details.
CONTEXT_KEY = "model_proxy_call"


def _request_headers(data: dict[str, Any]) -> dict[str, str]:
    """Headers of the client's original request, with lowercase names."""
    psr = data.get("proxy_server_request") or {}
    headers = psr.get("headers") or (data.get("metadata") or {}).get("headers") or {}
    return {str(k).lower(): str(v) for k, v in dict(headers).items()}


def _first_turn_fingerprint(data: dict[str, Any]) -> str:
    """Stable hash of the start of the conversation (system + 1st user message)."""
    system = data.get("system")
    messages = data.get("messages") or []
    first_user = next((m.get("content") for m in messages if isinstance(m, dict) and m.get("role") == "user"), None)
    if system is None:
        system = next((m.get("content") for m in messages if isinstance(m, dict) and m.get("role") == "system"), None)
    raw = json.dumps([system, first_user], sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def session_id_for(data: dict[str, Any]) -> str:
    """Picks the session id for this request."""
    headers = _request_headers(data)
    for name in SESSION_HEADERS:
        value = headers.get(name, "").strip()
        if value:
            return value[:128]
    return "gw-" + _first_turn_fingerprint(data)


class OpencodeSessionHook(CustomLogger):
    """Injects `x-opencode-session` and `User-Agent` before each upstream call."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        try:
            super().__init__(*args, **kwargs)
        except Exception:  # noqa: BLE001 - the hook must always be importable
            pass
        self._tool_tracker = ToolSetTracker()
        self._call_logger = CallLogger()

    async def async_pre_call_hook(self, user_api_key_dict, cache, data: dict, call_type):  # type: ignore[override]
        # Alias as sent by the client, before any @offpeak swap.
        requested_model = data.get("model") if isinstance(data, dict) else None
        # Off-peak DeepSeek: alias -> alias@offpeak (see routing.py).
        # Any failure leaves the alias as sent (normal, peak order).
        try:
            model = data.get("model")
            routed = route(model, load_routing()) if isinstance(model, str) else model
            if routed != model:
                data["model"] = routed
                print(f"[routing] {model} -> {routed} (DeepSeek off-peak)", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[routing] error, no swap: {exc}", flush=True)
        # Logs the request's tools (once per session/model and set).
        # Must never break the request: any error stays silent.
        try:
            names = tool_names(data)
            tracker = getattr(self, "_tool_tracker", None)
            if tracker is None:
                tracker = ToolSetTracker()
                self._tool_tracker = tracker
            if tracker.changed(session_id_for(data), requested_model, names):
                routed_model = data.get("model") if isinstance(data, dict) else requested_model
                display_model = (
                    f"{requested_model} -> {routed_model}" if routed_model != requested_model else requested_model
                )
                print(format_tools_line(display_model, names), flush=True)
        except Exception:  # noqa: BLE001
            pass
        extra = dict(data.get("extra_headers") or {})
        extra.setdefault("x-opencode-session", session_id_for(data))
        extra.setdefault("User-Agent", USER_AGENT)
        data["extra_headers"] = extra
        # Context for the call log (logs/calls.jsonl), read back in the
        # success/failure hooks through the request metadata.
        try:
            metadata = data.get("metadata")
            if not isinstance(metadata, dict):
                metadata = {}
                data["metadata"] = metadata
            metadata[CONTEXT_KEY] = {
                "session": extra.get("x-opencode-session"),
                "alias": requested_model,
                "routed": data.get("model"),
            }
        except Exception:  # noqa: BLE001
            pass
        return data

    def _log_call(self, kwargs: dict, status: str, error: Any, start_time: Any, end_time: Any) -> None:
        """Writes one line to logs/calls.jsonl. Never raises."""
        try:
            payload = kwargs.get("standard_logging_object") or {}
            params = kwargs.get("litellm_params") or {}
            metadata = params.get("metadata") or kwargs.get("metadata") or {}
            context = metadata.get(CONTEXT_KEY) or {}
            record = build_record(payload, context, status, error, _epoch(start_time), _epoch(end_time))
            logger = getattr(self, "_call_logger", None) or CallLogger()
            self._call_logger = logger
            logger.append(record)
        except Exception:  # noqa: BLE001
            pass

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):  # type: ignore[override]
        self._log_call(kwargs, "success", None, start_time, end_time)

    async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):  # type: ignore[override]
        self._log_call(kwargs, "failure", kwargs.get("exception"), start_time, end_time)


def _epoch(value: Any) -> float | None:
    """LiteLLM passes datetimes; build_record wants epoch seconds."""
    try:
        return value.timestamp()
    except AttributeError:
        return value if isinstance(value, (int, float)) else None


proxy_handler_instance = OpencodeSessionHook()
