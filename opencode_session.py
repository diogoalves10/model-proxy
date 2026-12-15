"""LiteLLM hook: adds the headers OpenCode Go requires.

Go rejects requests without `x-opencode-session` (MissingSessionID error) and
asks for its own user agent. The session id must be stable per conversation:

1. the client sends `x-opencode-session` or `x-session-id`: use that;
2. Claude Code sends `x-claude-code-session-id`: use that;
3. otherwise: hash of the system prompt + first user message, which does not
   change across the turns of the same conversation.

Wired in config.yaml under `litellm_settings.callbacks`.

Also resolves the `auto` alias to a tier (auto_route.py) before the off-peak
swap, so `auto` can end in `executor@offpeak`. Any routing error falls back
to `executor`; the request is never broken by the router.

Also registers `GET /model-proxy/aliases` (alias_endpoint.py) on the proxy app.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections import OrderedDict
from typing import Any

from litellm.integrations.custom_logger import CustomLogger

from auto_route import AutoRouter
from calls_log import CallLogger, build_record

try:
    from jev_client import JevClient
except Exception:  # noqa: BLE001 - Jev is optional; a broken classifier must
    JevClient = None  # never stop the proxy from starting (rules still work)
from routing import load_routing, route
from tools_log import ToolSetTracker, format_tools_line, tool_names

USER_AGENT = "model-proxy/0.1 (litellm)"
SESSION_HEADERS = ("x-opencode-session", "x-session-id", "x-claude-code-session-id")
# Where the pre-call hook stores the alias and session for the success/failure
# hooks. LiteLLM carries `metadata` through to model_call_details.
CONTEXT_KEY = "model_proxy_call"
# Pre-call contexts kept in memory until the success/failure hook reads them.
CONTEXT_LIMIT = 2000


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
        self._auto_router = AutoRouter()
        try:
            self._jev_client = JevClient() if JevClient is not None else None
            self._auto_router._jev = self._jev_client  # optional classifier
        except Exception:  # noqa: BLE001 - Jev is optional; never break the hook
            self._jev_client = None

    def _jev_active(self, config) -> bool:
        """True when a Jev call is expected (enabled + key) for this config.

        Only then is resolution run off the event loop; with Jev off the
        cheap synchronous rules path stays on the loop.
        """
        try:
            from jev_client import jev_enabled

            return jev_enabled(config)
        except Exception:  # noqa: BLE001
            return False

    async def _resolve_auto_async(self, data: dict) -> tuple[str, str, str] | None:
        """Async form of `_resolve_auto`: off-loop only when Jev is active."""
        if not isinstance(data, dict) or data.get("model") != "auto":
            return None
        try:
            config = load_routing().get("auto_route")
        except Exception:  # noqa: BLE001 - _resolve_auto handles failures
            config = None
        if self._jev_active(config):
            return await asyncio.to_thread(self._resolve_auto, data)
        return self._resolve_auto(data)

    def _resolve_auto(self, data: dict) -> tuple[str, str, str] | None:
        """(tier, rule, source) for an `auto` request; None for other aliases.

        source is "jev" when the optional Jev classifier picked the tier,
        else "rules". Safe on every error: falls back to executor with rule
        "error". The log line never contains message content, and an
        exception's text can contain some, so only the exception type is
        printed.
        """
        if not isinstance(data, dict) or data.get("model") != "auto":
            return None
        tier, rule, source = "executor", "error", "rules"
        try:
            router = getattr(self, "_auto_router", None)
            if router is None:
                router = AutoRouter()
                self._auto_router = router
            # Inject the Jev client lazily so a hook built before Jev existed
            # (or with a test double) still works rules-only.
            if getattr(router, "_jev", None) is None:
                try:
                    existing = getattr(self, "_jev_client", None)
                    if existing is not None:
                        router._jev = existing
                        self._jev_client = existing
                    elif JevClient is not None:
                        router._jev = JevClient()
                        self._jev_client = router._jev
                except Exception:  # noqa: BLE001
                    pass
            config = load_routing().get("auto_route")
            tier, rule, source = router.decide_with_sources(
                data,
                config,
                session_id_for(data),
                _request_headers(data),
            )
        except Exception as exc:  # noqa: BLE001 - never break a request
            print(f"[auto] error ({type(exc).__name__}), using executor", flush=True)
            tier, rule, source = "executor", "error", "rules"
        data["model"] = tier
        if rule != "error":
            # "source: jev" is shown only when Jev decided; rules-decided
            # lines keep the original "[auto] auto -> <tier> (rule: ...)"
            # shape. The source is always recorded in logs/calls.jsonl.
            suffix = ", source: jev" if source == "jev" else ""
            print(f"[auto] auto -> {tier} (rule: {rule}{suffix})", flush=True)
        return (tier, rule, source)

    async def async_pre_call_hook(self, user_api_key_dict, cache, data: dict, call_type):  # type: ignore[override]
        # Alias as sent by the client, before any @offpeak swap.
        requested_model = data.get("model") if isinstance(data, dict) else None
        # The `auto` alias resolves to a tier first (auto_route.py); the
        # off-peak swap then applies to that tier, so `auto` can end in
        # `executor@offpeak`. Any error falls back to `executor`.
        auto = await self._resolve_auto_async(data) if isinstance(data, dict) else None
        # Off-peak DeepSeek: alias -> alias@offpeak (see routing.py).
        # Any failure leaves the alias as sent (normal, peak order).
        try:
            model = data.get("model")
            routed = route(model, load_routing()) if isinstance(model, str) else model
            if routed != model:
                data["model"] = routed
                print(f"[routing] {model} -> {routed} (DeepSeek off-peak)", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[routing] error ({type(exc).__name__}), no swap", flush=True)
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
        # success/failure hooks. LiteLLM does not carry custom metadata the
        # same way on every route (/v1/messages uses `litellm_metadata`), so
        # the context is also kept in memory, keyed by the request call id.
        try:
            context = {
                "session": extra.get("x-opencode-session"),
                "alias": requested_model,
                "routed": data.get("model"),
            }
            if auto is not None:
                context["auto_tier"], context["auto_rule"], context["auto_source"] = auto
            call_id = data.get("litellm_call_id")
            if isinstance(call_id, str) and call_id:
                self._remember(call_id, context)
            for key in ("metadata", "litellm_metadata"):
                if isinstance(data.get(key), dict):
                    data[key][CONTEXT_KEY] = context
            if not isinstance(data.get("metadata"), dict) and not isinstance(data.get("litellm_metadata"), dict):
                data["metadata"] = {CONTEXT_KEY: context}
        except Exception:  # noqa: BLE001
            pass
        return data

    def _remember(self, call_id: str, context: dict) -> None:
        contexts = getattr(self, "_contexts", None)
        if contexts is None:
            contexts = self._contexts = OrderedDict()
        contexts[call_id] = context
        while len(contexts) > CONTEXT_LIMIT:
            contexts.popitem(last=False)

    def _context_for(self, kwargs: dict, payload: dict) -> dict:
        """Context stored by the pre-call hook, by call id or from metadata."""
        contexts = getattr(self, "_contexts", None) or {}
        for call_id in (payload.get("litellm_call_id"), kwargs.get("litellm_call_id")):
            if isinstance(call_id, str) and call_id in contexts:
                return contexts.pop(call_id)
        params = kwargs.get("litellm_params") or {}
        for source in (params.get("metadata"), params.get("litellm_metadata"), kwargs.get("metadata"),
                       kwargs.get("litellm_metadata")):
            if isinstance(source, dict) and isinstance(source.get(CONTEXT_KEY), dict):
                return source[CONTEXT_KEY]
        return {}

    def _log_call(self, kwargs: dict, status: str, error: Any, start_time: Any, end_time: Any) -> None:
        """Writes one line to logs/calls.jsonl. Never raises."""
        try:
            payload = kwargs.get("standard_logging_object") or {}
            if not isinstance(payload, dict):
                payload = {}
            context = self._context_for(kwargs, payload)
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

try:
    from alias_endpoint import register as _register_aliases

    _register_aliases()
except Exception as exc:  # noqa: BLE001 - a broken endpoint must not stop the callback loading
    print(f"[aliases] endpoint not registered: {type(exc).__name__}: {exc}", flush=True)
