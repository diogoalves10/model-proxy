"""Gera config.yaml a partir de profiles.yaml e do perfil ativo (.profile).

Uso: python scripts/build_config.py [--show]
  --show  só mostra o perfil ativo e o mapa de aliases, sem escrever.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from routing import ROUTING_FILE, SUFFIX, is_peak, offpeak_chain  # noqa: E402

PROFILES = ROOT / "profiles.yaml"
ACTIVE = ROOT / ".profile"
CONFIG = ROOT / "config.yaml"
TIERS = ("planner", "executor", "fast", "trivial")

HEADER = """\
# GERADO por scripts/build_config.py a partir de profiles.yaml. NÃO EDITAR À MÃO.
# Perfil: {profile} (pedido: {requested}). Gerado em {now}.
# Trocar: .\\scripts\\switch.ps1 ember-sub | ember | go | auto
"""

SETTINGS: dict[str, Any] = {
    # Ignora parâmetros que o upstream não suporta (o Claude Code envia campos Anthropic)
    "drop_params": True,
    # Injeta x-opencode-session + User-Agent (o Go rejeita pedidos sem sessão)
    "callbacks": "opencode_session.proxy_handler_instance",
    # 1 tentativa extra só: cada retry também gasta quota
    "num_retries": 1,
    "request_timeout": 600,
}


def requested_profile() -> str:
    return ACTIVE.read_text(encoding="utf-8").strip() if ACTIVE.exists() else "auto"


def resolve_profile(spec: dict[str, Any], requested: str) -> str:
    """'auto' = primeiro perfil de auto_order ainda dentro da validade."""
    profiles: dict[str, Any] = spec["profiles"]
    if requested != "auto":
        if requested not in profiles:
            raise SystemExit(f"Perfil desconhecido: {requested}. Disponíveis: {', '.join(profiles)}, auto")
        return requested
    now = datetime.now(timezone.utc)
    for name in spec.get("auto_order", list(profiles)):
        until = profiles[name].get("until")
        if until is None or now <= datetime.fromisoformat(until):
            return name
    return list(profiles)[-1]


def offpeak_tiers(spec: dict[str, Any], tiers: dict[str, list[str]]) -> dict[str, list[str]]:
    """Cadeias fora da ponta, só para os níveis em offpeak.tiers que mudam de facto."""
    cfg = spec.get("offpeak") or {}
    model = cfg.get("model")
    if not model:
        return {}
    if model not in spec["catalog"]:
        raise SystemExit(f"offpeak.model fora do catálogo: {model}")
    free = set(cfg.get("free", []))
    out = {}
    for t in cfg.get("tiers", []):
        chain = offpeak_chain(tiers[t], model, free)
        if chain != tiers[t]:
            out[t] = chain
    return out


def routing_data(spec: dict[str, Any], profile: str) -> dict[str, Any]:
    """Conteúdo do routing.json lido pelo hook: aliases com grupo @offpeak e janela de ponta."""
    tiers = {t: spec["profiles"][profile][t] for t in TIERS}
    off = offpeak_tiers(spec, tiers)
    aliases = list(off) + [a for a, t in spec.get("claude_aliases", {}).items() if t in off]
    return {"profile": profile, "offpeak_aliases": aliases, "peak": (spec.get("offpeak") or {}).get("peak", {})}


def build(spec: dict[str, Any], profile: str) -> dict[str, Any]:
    catalog: dict[str, dict[str, Any]] = spec["catalog"]
    tiers: dict[str, list[str]] = {t: spec["profiles"][profile][t] for t in TIERS}
    for tier, chain in tiers.items():
        missing = [m for m in chain if m not in catalog]
        if missing:
            raise SystemExit(f"{profile}.{tier}: modelos fora do catálogo: {missing}")

    def entry(name: str, target: str) -> dict[str, Any]:
        params = dict(catalog[target])
        info = params.pop("model_info", None)  # ex.: supports_reasoning (não é parâmetro do LiteLLM)
        out: dict[str, Any] = {"model_name": name, "litellm_params": params}
        if info:
            out["model_info"] = dict(info)
        return out

    model_list = [entry(t, chain[0]) for t, chain in tiers.items()]
    for alias, tier in spec.get("claude_aliases", {}).items():
        model_list.append(entry(alias, tiers[tier][0]))

    # Grupos "<alias>@offpeak": a mesma cadeia com o DeepSeek à frente, usados
    # pelo hook do proxy fora da hora de ponta (routing.py).
    off = offpeak_tiers(spec, tiers)
    off_aliases = {t: t for t in off}
    for alias, tier in spec.get("claude_aliases", {}).items():
        if tier in off:
            off_aliases[alias] = tier
    for alias, tier in off_aliases.items():
        model_list.append(entry(alias + SUFFIX, off[tier][0]))
    # Todos os modelos do catálogo pelo nome exato (escolha pontual + alvos de fallback)
    model_list += [entry(name, name) for name in catalog]

    fallbacks = [{t: chain[1:]} for t, chain in tiers.items() if len(chain) > 1]
    for alias, tier in spec.get("claude_aliases", {}).items():
        if len(tiers[tier]) > 1:
            fallbacks.append({alias: tiers[tier][1:]})
    for alias, tier in off_aliases.items():
        if len(off[tier]) > 1:
            fallbacks.append({alias + SUFFIX: off[tier][1:]})

    ctx = []
    for src, dst in spec.get("context_window_fallbacks", {}).items():
        ctx.append({src: [dst]})
        for alias, tier in spec.get("claude_aliases", {}).items():
            if tier == src:
                ctx.append({alias: [k for k, v in spec["claude_aliases"].items() if v == dst]})

    return {
        "model_list": model_list,
        "litellm_settings": {**SETTINGS, "fallbacks": fallbacks, "context_window_fallbacks": ctx},
        "general_settings": {"master_key": "os.environ/LITELLM_MASTER_KEY"},
    }


WHY = {
    "muse-ember": "grátis até 15/12",
    "kimi-k3.1-pro": "o melhor a planear (Terminal-Bench 59,7%)",
    "glm-5.4": "reserva do Kimi",
    "step-5": "bom e conciso; quota $60/mês",
    "minimax-m4": "forte, mas quota só $15/mês",
    "deepseek-v4.1-flash": "barato ($0,15/$0,60); preço a dobrar na hora de ponta",
    "minimax-m3.1-flash": "reserva barata",
    "hy4-flash": "o mais barato ($0,07/$0,28)",
    "gpt-6-luna": "reserva para tarefas curtas",
}
USE = {
    "planner": "planear (Opus no Claude Code)",
    "executor": "escrever código (Sonnet no Claude Code)",
    "fast": "subagents e tarefas rápidas (Haiku)",
    "trivial": "títulos, commits, resumos curtos",
}


def describe(spec: dict[str, Any], profile: str, requested: str) -> str:
    p = spec["profiles"][profile]
    tiers = {t: p[t] for t in TIERS}
    off = offpeak_tiers(spec, tiers)
    peak_cfg = (spec.get("offpeak") or {}).get("peak", {})
    peak = is_peak(peak_cfg) if off else True
    now = datetime.now(timezone.utc).strftime("%a %H:%M UTC")
    lines = [f"Perfil ativo: {profile}" + (" (auto)" if requested == "auto" else "")]
    if p.get("until"):
        lines.append(f"Válido até: {p['until']}")
    if off:
        state = "HORA DE PONTA do DeepSeek (preço a dobrar): ordem normal" if peak else \
            "fora da hora de ponta: DeepSeek à frente em " + ", ".join(off)
        lines.append(f"Agora ({now}): {state}")
    lines.append("")
    lines.append("Agora está a ser usado:")
    for t in TIERS:
        chain = tiers[t] if peak or t not in off else off[t]
        fb = f"  | se falhar: {' -> '.join(chain[1:])}" if len(chain) > 1 else ""
        lines.append(f"  {t:<9} {chain[0]:<20} porque: {WHY.get(chain[0], '-')}  [{USE[t]}]{fb}")
    lines.append("")
    lines.append("Modelos pelo nome exato: " + ", ".join(spec["catalog"]))
    return "\n".join(lines)


def main() -> None:
    spec = yaml.safe_load(PROFILES.read_text(encoding="utf-8"))
    requested = requested_profile()
    profile = resolve_profile(spec, requested)
    if "--show" not in sys.argv:
        cfg = build(spec, profile)
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        body = yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True, width=120)
        CONFIG.write_text(HEADER.format(profile=profile, requested=requested, now=now) + body, encoding="utf-8")
        ROUTING_FILE.write_text(json.dumps(routing_data(spec, profile), indent=2), encoding="utf-8")
    print(describe(spec, profile, requested))


if __name__ == "__main__":
    main()
