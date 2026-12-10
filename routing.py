"""Hora de ponta do DeepSeek e escolha do grupo "@offpeak".

O OpenCode Go cobra o DeepSeek V4.1 Flash a dobrar (multiplicador 2x) nos dias
úteis, em UTC, das 01:00 às 04:00 e das 06:00 às 10:00 (campo
`cost.multipliers` em https://opencode.ai/inference/go/v1/models). Fora
dessas horas, os níveis listados em `profiles.yaml` -> `offpeak.tiers` põem o
DeepSeek à frente: o build_config.py gera um grupo `<alias>@offpeak` e o hook
do proxy (opencode_session.py) troca o alias pedido por esse grupo.

Lógica pura, sem LiteLLM: usada pelo build_config.py, pelo hook e nos testes.
"""

from __future__ import annotations

import json
from datetime import datetime, time, timezone
from pathlib import Path
from typing import Any

ROUTING_FILE = Path(__file__).resolve().parent / "routing.json"
SUFFIX = "@offpeak"
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _hm(value: str) -> time:
    h, m = value.split(":")
    return time(int(h), int(m))


def is_peak(peak: dict[str, Any], now: datetime | None = None) -> bool:
    """True se `now` (UTC) cai numa janela de ponta: dia em `days` e hora em [início, fim)."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if DAYS[now.weekday()] not in peak.get("days", []):
        return False
    t = now.time()
    return any(_hm(a) <= t < _hm(b) for a, b in peak.get("hours", []))


def offpeak_chain(chain: list[str], model: str, free: set[str]) -> list[str]:
    """`model` passa para a frente, mas atrás dos modelos grátis que já liderem a lista."""
    rest = [m for m in chain if m != model]
    lead = 0
    while lead < len(rest) and rest[lead] in free:
        lead += 1
    return rest[:lead] + [model] + rest[lead:]


def load_routing(path: Path = ROUTING_FILE) -> dict[str, Any]:
    """routing.json gerado pelo build_config.py; vazio se não existir (sem troca)."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def route(model: str, routing: dict[str, Any], now: datetime | None = None) -> str:
    """Alias efetivo: `<model>@offpeak` fora da ponta, se esse grupo existir; senão `model`."""
    if not model or model.endswith(SUFFIX) or model not in routing.get("offpeak_aliases", []):
        return model
    return model if is_peak(routing.get("peak", {}), now) else model + SUFFIX
