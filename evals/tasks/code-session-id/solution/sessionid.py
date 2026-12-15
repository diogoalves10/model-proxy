"""Pick the session id for one proxy request.

1. A client session header wins (case-insensitive names, fixed
   precedence, blank values skipped, trimmed value capped at 128
   characters).
2. Otherwise a stable fingerprint: "gw-" plus the first 32 hex chars
   of the SHA-256 of the JSON encoding of [system_text, first_user_text].
   Text comes from strings or text blocks alike; volatile
   <system-reminder> spans in the first user message are removed
   depth-aware, so nested reminders are removed with their outer span.
Malformed input degrades gracefully instead of raising.
"""
import hashlib
import json

SESSION_HEADERS = ("x-opencode-session", "x-session-id", "x-claude-code-session-id")
_OPEN_TAG = "<system-reminder>"
_CLOSE_TAG = "</system-reminder>"


def _request_headers(data):
    """Headers of the client's original request, with lowercase names."""
    if not isinstance(data, dict):
        return {}
    psr = data.get("proxy_server_request")
    headers = psr.get("headers") if isinstance(psr, dict) else None
    if not isinstance(headers, dict):
        metadata = data.get("metadata")
        headers = metadata.get("headers") if isinstance(metadata, dict) else None
    if not isinstance(headers, dict):
        return {}
    return {str(k).lower(): v for k, v in headers.items()}


def _content_text(content):
    """Text of a message content: a string, or text blocks joined."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and isinstance(block.get("text"), str):
                parts.append(block["text"])
        return "".join(parts)
    return ""


def _first_content(messages, role):
    for message in messages:
        if isinstance(message, dict) and message.get("role") == role:
            return _content_text(message.get("content"))
    return ""


def _strip_reminders(text):
    """Remove every <system-reminder> span, nesting-aware by depth.

    An opening tag starts (or nests) a removed span; only the closing
    tag that balances it ends the span, so inner text like "z" in
    "x<system-reminder>y</system-reminder>z" is removed with the outer
    span. A closing tag with no open span is kept as plain text, and
    an unclosed span removes the rest of the string. A self-closing
    form such as "<system-reminder/>" is not a span.
    """
    out = []
    depth = 0
    i = 0
    open_len = len(_OPEN_TAG)
    close_len = len(_CLOSE_TAG)
    while i < len(text):
        if text.startswith(_OPEN_TAG, i):
            depth += 1
            i += open_len
            continue
        if text.startswith(_CLOSE_TAG, i):
            if depth > 0:
                depth -= 1
                i += close_len
                continue
            out.append(_CLOSE_TAG)
            i += close_len
            continue
        if depth == 0:
            out.append(text[i])
        i += 1
    return "".join(out)


def _first_turn_fingerprint(data):
    """Stable hash of the start of the conversation (system + 1st user message)."""
    messages = data.get("messages") if isinstance(data.get("messages"), list) else []
    system = data.get("system")
    system_text = _content_text(system) if system is not None else _first_content(messages, "system")
    first_user = _strip_reminders(_first_content(messages, "user"))
    raw = json.dumps([system_text, first_user], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def session_id_for(data):
    """Picks the session id for this request."""
    if not isinstance(data, dict):
        data = {}
    headers = _request_headers(data)
    for name in SESSION_HEADERS:
        value = headers.get(name)
        if isinstance(value, str) and value.strip():
            return value.strip()[:128]
    return "gw-" + _first_turn_fingerprint(data)
