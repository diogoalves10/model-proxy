"""Registo das tools que cada cliente envia ao proxy (lógica pura, sem LiteLLM).

Usado por `opencode_session.py` para escrever no log (stdout -> logs/proxy.log)
quais as tools de cada pedido, sem repetir a linha quando o conjunto não muda
na mesma sessão/modelo.
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Any


def tool_names(data: Any) -> list[str]:
    """Nomes das tools em `data`, na ordem do pedido (OpenAI e Anthropic)."""
    try:
        tools = data.get("tools") if isinstance(data, dict) else None
    except Exception:
        return []
    if not isinstance(tools, (list, tuple)):
        return []
    names: list[str] = []
    for entry in tools:
        try:
            if not isinstance(entry, dict):
                continue
            name = None
            fn = entry.get("function")
            if isinstance(fn, dict):
                name = fn.get("name")
            if not (isinstance(name, str) and name):
                name = entry.get("name")
            if isinstance(name, str) and name:
                names.append(name)
        except Exception:
            continue
    return names


def format_tools_line(model: Any, names: Any, limit: int = 40) -> str:
    """Linha `[tools] ...` com os nomes (truncada acima de `limit`)."""
    if names is None:
        names_list: list[Any] = []
    elif isinstance(names, (str, bytes)):
        names_list = [names]
    else:
        try:
            names_list = list(names)
        except Exception:
            names_list = []
    try:
        lim = int(limit)
    except Exception:
        lim = 40
    if lim < 0:
        lim = 0
    total = len(names_list)
    if total == 0:
        return f"[tools] {model} (0): sem tools"
    shown = [str(n) for n in names_list[:lim]]
    text = ", ".join(shown)
    if total > lim:
        extra = total - lim
        text = f"{text}, ..., (+{extra} more)" if text else f"..., (+{extra} more)"
    return f"[tools] {model} ({total}): {text}"


class ToolSetTracker:
    """Diz se o conjunto de tools de uma sessão mudou desde a última vez."""

    MAX_KEYS = 1000

    def __init__(self, max_keys: int = 1000) -> None:
        try:
            max_keys = int(max_keys)
        except Exception:
            max_keys = self.MAX_KEYS
        self.max_keys = max_keys if max_keys > 0 else self.MAX_KEYS
        self._seen: OrderedDict[Any, tuple[str, ...]] = OrderedDict()

    def __len__(self) -> int:
        return len(self._seen)

    def _key(self, session_id: Any, model: Any) -> Any:
        try:
            hash((session_id, model))
        except Exception:
            return (repr(session_id), repr(model))
        return (session_id, model)

    def changed(self, session_id: Any, model: Any, names: Any) -> bool:
        """True na primeira vez e sempre que o conjunto ordenado muda."""
        if names is None:
            names_list: list[Any] = []
        elif isinstance(names, (str, bytes)):
            names_list = [names]
        else:
            try:
                names_list = list(names)
            except Exception:
                names_list = []
        current = tuple(sorted(str(n) for n in names_list if n is not None))
        key = self._key(session_id, model)
        previous = self._seen.get(key)
        if previous is not None and previous == current:
            return False
        self._seen[key] = current
        self._seen.move_to_end(key)
        while len(self._seen) > self.max_keys:
            self._seen.popitem(last=False)
        return True
