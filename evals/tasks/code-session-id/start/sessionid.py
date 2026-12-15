"""Pick the session id for one proxy request."""
import hashlib
import json

SESSION_HEADERS = ("x-opencode-session", "x-session-id", "x-claude-code-session-id")


def _request_headers(data):
    """Headers of the client's original request, with lowercase names."""
    psr = data.get("proxy_server_request") or {}
    headers = psr.get("headers") or (data.get("metadata") or {}).get("headers") or {}
    return {str(k).lower(): str(v) for k, v in dict(headers).items()}


def _first_turn_fingerprint(data):
    """Stable hash of the start of the conversation (system + 1st user message)."""
    system = data.get("system")
    messages = data.get("messages") or []
    first_user = next((m.get("content") for m in messages if isinstance(m, dict) and m.get("role") == "user"), None)
    if system is None:
        system = next((m.get("content") for m in messages if isinstance(m, dict) and m.get("role") == "system"), None)
    raw = json.dumps([system, first_user], sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def session_id_for(data):
    """Picks the session id for this request."""
    headers = _request_headers(data)
    for name in SESSION_HEADERS:
        value = headers.get(name, "").strip()
        if value:
            return value[:128]
    return "gw-" + _first_turn_fingerprint(data)
