"""Hook LiteLLM: acrescenta os headers que o OpenCode Go exige.

O Go rejeita pedidos sem `x-opencode-session` (erro MissingSessionID) e pede
um user agent próprio. O id de sessão tem de ser estável por conversa:

1. o cliente manda `x-opencode-session` ou `x-session-id`: usa esse;
2. o Claude Code manda `x-claude-code-session-id`: usa esse;
3. senão: hash do system prompt + primeira mensagem do utilizador, que não
   muda ao longo dos turnos da mesma conversa.

Ligado no config.yaml em `litellm_settings.callbacks`.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from litellm.integrations.custom_logger import CustomLogger

from routing import load_routing, route
from tools_log import ToolSetTracker, format_tools_line, tool_names

USER_AGENT = "model-proxy/0.1 (litellm)"
SESSION_HEADERS = ("x-opencode-session", "x-session-id", "x-claude-code-session-id")


def _request_headers(data: dict[str, Any]) -> dict[str, str]:
    """Headers do pedido original do cliente, com nomes em minúsculas."""
    psr = data.get("proxy_server_request") or {}
    headers = psr.get("headers") or (data.get("metadata") or {}).get("headers") or {}
    return {str(k).lower(): str(v) for k, v in dict(headers).items()}


def _first_turn_fingerprint(data: dict[str, Any]) -> str:
    """Hash estável do início da conversa (system + 1ª mensagem do user)."""
    system = data.get("system")
    messages = data.get("messages") or []
    first_user = next((m.get("content") for m in messages if isinstance(m, dict) and m.get("role") == "user"), None)
    if system is None:
        system = next((m.get("content") for m in messages if isinstance(m, dict) and m.get("role") == "system"), None)
    raw = json.dumps([system, first_user], sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def session_id_for(data: dict[str, Any]) -> str:
    """Escolhe o id de sessão para este pedido."""
    headers = _request_headers(data)
    for name in SESSION_HEADERS:
        value = headers.get(name, "").strip()
        if value:
            return value[:128]
    return "gw-" + _first_turn_fingerprint(data)


class OpencodeSessionHook(CustomLogger):
    """Injeta `x-opencode-session` e `User-Agent` antes de cada chamada ao upstream."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        try:
            super().__init__(*args, **kwargs)
        except Exception:  # noqa: BLE001 - o hook tem de poder ser importado sempre
            pass
        self._tool_tracker = ToolSetTracker()

    async def async_pre_call_hook(self, user_api_key_dict, cache, data: dict, call_type):  # type: ignore[override]
        # Alias como veio do cliente, antes de qualquer troca @offpeak.
        requested_model = data.get("model") if isinstance(data, dict) else None
        # Fora da ponta do DeepSeek: alias -> alias@offpeak (ver routing.py).
        # Qualquer falha deixa o alias como veio (ordem normal, de ponta).
        try:
            model = data.get("model")
            routed = route(model, load_routing()) if isinstance(model, str) else model
            if routed != model:
                data["model"] = routed
                print(f"[routing] {model} -> {routed} (DeepSeek fora da hora de ponta)", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[routing] erro, sem troca: {exc}", flush=True)
        # Regista as tools do pedido (uma vez por sessão/modelo e conjunto).
        # Nunca pode partir o pedido: qualquer erro fica em silêncio.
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
        return data


proxy_handler_instance = OpencodeSessionHook()
