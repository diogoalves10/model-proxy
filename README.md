# model-proxy

## What it is

Local LiteLLM proxy over the OpenCode Go subscription and Meta Muse Ember. Exposes `/v1/messages` (Anthropic format) for Claude Code and `/v1/chat/completions` (OpenAI format) for your own agents.
Clients use the `planner`, `executor`, `fast` and `trivial` aliases. For Claude Code there are Anthropic-named aliases (`claude-opus-5-5`, `claude-sonnet-5-5`, `claude-haiku-5-5`); `trivial` has no Claude name. The chains below are from `profiles.yaml`, the source of truth (`config.yaml` is generated from it).

| Alias | Claude Code name | Purpose | Chain in `go` | Chain in `ember-sub` |
|---|---|---|---|---|
| `planner` | `claude-opus-5-5` | planning, orchestrating, reviewing plans, hard bugs | `kimi-k3.1-pro` -> `glm-5.4` | `kimi-k3.1-pro` -> `glm-5.4` |
| `executor` | `claude-sonnet-5-5` | editing code, fixing tests, tool calls | `step-5` -> `minimax-m4` | `step-5` -> `minimax-m4` |
| `fast` | `claude-haiku-5-5` | subagents, codebase search, simple tasks | `deepseek-v4.1-flash` -> `minimax-m3.1-flash` | `muse-ember` -> `deepseek-v4.1-flash` -> `minimax-m3.1-flash` |
| `trivial` | — | titles, summaries, classification, commit messages | `hy4-flash` -> `gpt-6-luna` -> `deepseek-v4.1-flash` | `muse-ember` -> `hy4-flash` -> `gpt-6-luna` |

The default profile is `auto` when `.profile` is missing. Its `auto_order` is `[ember-sub, go]`, so `auto` is `ember-sub` until the `until` date (2026-12-15 23:59 PT), then `go`; it is not the `ember` profile. The date is checked only when the config is generated, at each start or switch: a proxy that keeps running after the date keeps using Ember. Ember is free until that date, then costs $0.07 / $0.35 per 1M tokens (input/output). A pinned profile (`ember`, `ember-sub`) never moves to `go` by itself: `until` only matters for `auto`.

Off-peak: DeepSeek costs double at peak, Mon-Fri 01:00-04:00 and 06:00-10:00 UTC. Outside peak (weekends included) the hook swaps to `<alias>@offpeak`. With today's profiles only `executor` (and `claude-sonnet-5-5`) actually changes: `fast` already has DeepSeek first, or right behind Ember. Off-peak `executor` is `deepseek-v4.1-flash` -> `step-5` -> `minimax-m4` (in `ember`, Ember stays ahead of it).

`.\scripts\switch.ps1 -Show` shows what is in use now.

## Structure

| Folder / file | What it is |
|---|---|
| `profiles.yaml` | source of truth: models, aliases and profiles |
| `scripts/build_config.py` | generates `config.yaml` and `routing.json` (both out of git) |
| `opencode_session.py`, `routing.py`, `tools_log.py`, `calls_log.py`, `auto_route.py`, `jev_client.py` | proxy hook: session header, off-peak swap, tools log, calls log (`logs\calls.jsonl`), rule-based `auto` routing, optional Jev classifier (off by default) |
| `scripts/` | start, profile switch, smoke test, quota, autostart, `claude-gw.ps1` |
| `tests/` | `.venv\Scripts\python -m unittest discover -s tests` |
| `clients/claude-code/` | Claude Code settings; copy `settings-opencode.example.json` to `settings-opencode.json` and put in the master key |
| `clients/opencode/` | OpenCode CLI config, direct to Go |
| `examples/` | minimal agent with tool calling through the proxy |
| `MODELS.md` | current model policy |
| `docs/research/` | research and benchmarks behind `MODELS.md` |
| `docs/history/` | initial plan and 2026-12-09 summary |
| `evals/` | model/routing evals: 15 tasks, offline runner (`evals\run.py --dry-run`), labelled routing set |

## How it is used

- Run `.\scripts\smoke-test.ps1` to check the proxy (chat, messages, tool use, streaming).
- Headless Claude Code read and wrote files correctly through the proxy when tested on 2026-12-09. See also "Known limitations".
- `~/.claude\settings.json` has **no** `env` block: plain `claude` uses the Anthropic subscription. The proxy is used through the OpenCode chat (VS Code extension) or, on purpose, with `claude --settings`. A global `env` pointing at the proxy silently moves every Claude Code session onto the Go quota (this happened on 2026-12-10 and used the 5 h window).

## Switching models

**Global (every client at once): profiles.** The source is `profiles.yaml`. `config.yaml` is generated from it: do not edit it by hand.

```powershell
.\scripts\switch.ps1 auto     # ember-sub until 2026-12-15 23:59 PT, then go (checked at each start or switch)
.\scripts\switch.ps1 ember-sub # Muse Ember on fast/trivial, Go on planner/executor
.\scripts\switch.ps1 ember    # Muse Ember by default, Go as fallback
.\scripts\switch.ps1 go       # OpenCode Go only
.\scripts\switch.ps1          # regenerates after you edit profiles.yaml
.\scripts\switch.ps1 -Show    # shows what is in use now (profile, alias map, fallbacks, off-peak state)
```

The switch regenerates `config.yaml` and restarts the proxy in about 20 s. Clients change nothing, because they keep asking for `planner`, `executor`, `fast` or `trivial`.

**One-off (a single request): by exact name.** Every catalog model is also available by name: `model="kimi-k3.1-pro"`, `model="muse-ember"`, `model="minimax-m4"`, etc. Useful for your agents, the Copilot picker and `/model` in Claude Code.

**By subscription:**

| I want to use | How |
|---|---|
| Anthropic | `claude` (default, no proxy) |
| Proxy (Ember/Go) in Claude Code | `claude --settings <repo>\clients\claude-code\settings-opencode.json` |
| Go in VS Code | OpenCode panel (your own extension), model picker at the top |
| Proxy in agents or Copilot | `base_url http://127.0.0.1:4000/v1` + alias |

**Go quota:** `.\scripts\usage.ps1` shows the 5 h window, the week and the month. It spends no quota.

## Daily operation

- **Automatic proxy start at login:** run `.\scripts\install-autostart.ps1` once (scheduled task `model-proxy`, hidden, both output streams to `logs\proxy.log`). Remove with `-Uninstall`. Without this the proxy only runs if you start it with `.\scripts\start.ps1` or `.\scripts\switch.ps1`.
- **Logs:** a hidden start by `switch.ps1` writes stdout to `logs\proxy.log` and stderr to `logs\proxy.err.log`; `start.ps1` in a terminal prints to the terminal. `calls_log.py` writes one JSON line per LLM call (metadata only) to `logs\calls.jsonl`, rotated at 10 MB to `calls.jsonl.1`.
- **Smoke test:** `.\scripts\smoke-test.ps1` (with `-Upstream` it lists the real Go models).
- **Claude Code:** open `claude` normally.
- **Never expose port 4000 to the internet.**

## Switching to the Anthropic subscription

**In a one-off session**, without touching the global settings:

```powershell
claude --settings <repo>\clients\claude-code\settings-anthropic.json
```

That file restores `ANTHROPIC_BASE_URL=https://api.anthropic.com` and empties `ANTHROPIC_AUTH_TOKEN` and the `*_MODEL` vars, leaving the claude.ai login and the real Anthropic models.

**Permanently:** already done. The `env` block was removed from `~/.claude\settings.json` on 2026-12-10 (backup `settings.json.bak-20261210-223013`). Do not add it back.

**Important:** Claude Code's `settings.json` must be strict JSON. `//` or `/* */` comments make it fail to load ("Invalid or malformed JSON") and the CLI continues without the settings.

## GitHub Copilot in VS Code

Provider **Custom Endpoint**: `Chat: Manage Language Models` → Add provider → Custom Endpoint.
- Base URL: `http://127.0.0.1:4000/v1`
- Key: `LITELLM_MASTER_KEY`
- Models: `planner`, `executor`, `fast`, `trivial` (or the Anthropic names)
- API type: Chat Completions (also accepts Anthropic Messages)

Works in chat and agent mode; inline suggestions stay on the Copilot subscription.

## First start (from-scratch setup)

1. Copy `.env.example` to `.env`.
2. Fill in `OPENCODE_API_KEY` and generate `LITELLM_MASTER_KEY` with the command in `.env.example`. `META_MODEL_API_KEY` is optional; it is needed for `muse-ember` (see `.env.example`).
3. Start and validate, in this order:
   - (a) In one terminal: `.\scripts\start.ps1` (creates the venv and installs dependencies the 1st time).
   - (b) In another terminal: `.\scripts\smoke-test.ps1 -Upstream` (shows the real Go ids and tests the proxy).
   - (c) If any id is wrong, fix `profiles.yaml` and restart `start.ps1` (`config.yaml` is generated).
   - (d) `.\scripts\claude-gw.ps1` opens Claude Code through the proxy (alternative to the global settings).

If PowerShell blocks the scripts:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

## Using with your own agents

- `base_url`: `http://127.0.0.1:4000/v1`
- `api_key`: the value of `LITELLM_MASTER_KEY`
- `model`: an alias (`planner`, `executor`, `fast` or `trivial`) or `auto` (see "Letting the proxy choose: `auto`")

OpenAI SDK:

```python
import os
from openai import OpenAI

client = OpenAI(
    base_url="http://127.0.0.1:4000/v1",
    api_key=os.environ["LITELLM_MASTER_KEY"],
)
r = client.chat.completions.create(
    model="executor",
    messages=[{"role": "user", "content": "Hello"}],
)
print(r.choices[0].message.content)
```

Anthropic SDK (without `/v1` in `base_url`):

```python
import os
from anthropic import Anthropic

client = Anthropic(
    base_url="http://127.0.0.1:4000",
    api_key=os.environ["LITELLM_MASTER_KEY"],
)
r = client.messages.create(
    model="planner",
    max_tokens=256,
    messages=[{"role": "user", "content": "Hello"}],
)
print(r.content[0].text)
```

Full tool-calling example: `examples/agent_openai.py`.

## Which model is behind each alias

`GET /model-proxy/aliases` answers which real model a request to each alias would use first, right now (after the off-peak swap). The master key is required; without it the proxy answers 401.

```powershell
Invoke-RestMethod http://127.0.0.1:4000/model-proxy/aliases -Headers @{ Authorization = "Bearer $env:LITELLM_MASTER_KEY" }
```

Example answer, shortened to two aliases:

```json
{"version": 1, "profile": "go", "aliases": {
  "executor": {"model": "deepseek-v4.1-flash", "fallbacks": ["step-5", "minimax-m4"], "offpeak": true, "use": "writing code"},
  "auto": {"model": null, "fallbacks": [], "offpeak": false, "use": "proxy picks the tier per request (planner, executor, fast, trivial)", "routes_to": ["planner", "executor", "fast", "trivial"]},
  "planner": {"model": "kimi-k3.1-pro", "fallbacks": ["glm-5.4"], "offpeak": false, "use": "planning"}}}
```

`model` is the first catalog model of the active chain, `fallbacks` the rest of that chain in the configured order, and `offpeak` is true while the off-peak swap is active for that alias. `use` is a short text saying what the alias is for. Fallbacks are the configured order: this does not tell which model really answered a past call (that is `logs/calls.jsonl`).

The `auto` alias has no single model: `model` is `null`, `fallbacks` is empty, `offpeak` is false and `routes_to` lists the tiers it can pick between per request (see above).

Models called by exact name are not listed. An empty `aliases` means `routing.json` is old: run `.\scripts\switch.ps1`.

## Letting the proxy choose: `auto`

A client can ask for model `auto` and the proxy picks the tier itself. It is opt-in: the existing aliases keep their behaviour, and nothing changes unless a request says `auto`. The rules live in the `auto_route` block of `profiles.yaml` (thresholds and word lists in English and Portuguese) and run in the hook (`auto_route.py`, the off-peak swap then applies to the chosen tier, so `auto` can end in `executor@offpeak`). Any failure falls back to `executor`, never to an error.

Do not confuse the `auto` alias with the `auto` profile: the alias is a model name a client asks for; the profile is which `auto_order` entry is active (see "Switching models").

The rules, in order, run over the last real user message, the tools and the estimated size (characters / 4, media blocks count 1500 tokens):

| Order | Signal | Tier |
|---|---|---|
| 1 | background call (title, summary, commit message) | `trivial`; `fast` when the context is large |
| 2 | estimated context at or above `planner_context_tokens` | `planner` |
| 3 | tool-loop continuation of a conversation already decided | the tier already chosen (sticky) |
| 4 | subagent (by header or system text) | `planner` for the planning subagent, `executor` for an editing one, else `fast` |
| 5 | plan mode on (marker in system/reminder text of the current turn) | `planner` |
| 6 | wording intent of the last message is plan ("plan how to...", "plano...") | `planner` |
| 7 | only read-only tools, at least one file reader | `planner` (it cannot edit) |
| 8 | wording intent is edit ("fix...", "corrige...") | `executor` |
| 9 | wording intent trivial/search in a small context | `trivial` / `fast` |
| 10 | otherwise (including "ok, go on") | `executor` |

Stickiness: while a conversation continues a tool loop the tier stays fixed (a model change mid-loop loses the prompt cache); a new user message may change it. Decisions are logged without message content: `[auto] auto -> planner (rule: plan_words)` in the proxy log, and `auto_tier` / `auto_rule` / `auto_source` in each `logs/calls.jsonl` record, so the picks can be audited offline. To change the rules, edit the `auto_route` block in `profiles.yaml` and run `.\scripts\switch.ps1`.

Limits: the rules are heuristics. On the independent labelled set `evals/routing_set.json` they pick the expected tier for 27 of 42 requests (64%, 2026-12-15); 13 of the 15 misses fall back to `executor` and none picks `planner` by mistake. The weak spots are requests to review a design or split work (expected `planner`) and title or summary requests that arrive without the client's usual system text (expected `trivial`). They have not been scored against real traffic yet.

### Optional Jev classifier (off by default)

`jev_client.py` can sit in front of the rules: for a fresh user turn it sends Jev (TypeSafe AI) a short summary and uses its answer when confident, falling back to the rules otherwise. It ships **switched off** and answers only from fake transports in tests. It is active only when BOTH hold:

- `auto_route.jev.enabled: true` in `profiles.yaml` (default `false`), and
- `JEV_API_KEY` is set in the environment (`.env.example` has the placeholder).

With either missing, **no network call is ever made** (proved by tests). Hard limit 300 ms (`jev.timeout_ms` accepts only 1..300; larger values are rejected by validation and clamped at runtime); a timeout, an error, an unknown value, a missing/non-finite/out-of-range confidence, or a confidence below `jev.min_confidence` (0.7) falls back to the rules, and a thread-safe circuit breaker (`failure_threshold` failures, then `cooldown_seconds` off) stops trying for a while. Tool-loop continuations, background calls, over-threshold contexts, plan mode, subagent outcomes and read-only-tool turns skip Jev entirely: Jev sits in front of the wording/default rules, never in front of the deterministic explicit signals. Decisions are logged as `[auto] auto -> planner (rule: jev, source: jev)` and recorded as `auto_source` (`jev` / `rules`) in `logs/calls.jsonl`.

**Privacy note:** only a summary leaves the machine: the last real user message cut to `jev.limit_chars` (500), the number of tools and the estimated context size. The system prompt, tool results and file content are never sent. Key-like strings, e-mails and user paths are redacted and replaced with placeholders before sending. Redaction is pattern based and best effort: do not enable Jev for conversations that must stay private.

**Unverified adapter:** the exact Jev request/response format could not be confirmed (the official docs were not reachable while writing this), so it is guessed from the facts in `docs/history/PLAN.md` 2.3 (endpoint `POST https://api.typesafe.ai/v1/systemone`, model `jev-latest`, a state plus typed questions) and kept in one small adapter in `jev_client.py`, marked unverified. Do not rely on it until the official docs have been read and the adapter fixed. Jev is recent and has no compliance certifications; use only in personal projects.

## Variables claude-gw.ps1 sets

Process scope only; it does not touch settings files.

| Variable | Value |
|---|---|
| `ANTHROPIC_BASE_URL` | `http://127.0.0.1:4000` |
| `ANTHROPIC_AUTH_TOKEN` | `LITELLM_MASTER_KEY` |
| `ANTHROPIC_MODEL` | `planner` |
| `ANTHROPIC_DEFAULT_OPUS_MODEL` | `planner` |
| `ANTHROPIC_DEFAULT_SONNET_MODEL` | `executor` |
| `ANTHROPIC_DEFAULT_HAIKU_MODEL` | `fast` |
| `CLAUDE_CODE_SUBAGENT_MODEL` | `fast` |
| `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` | `1` |
| `CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS` | `1` |

It also removes `ANTHROPIC_API_KEY` and `OPENCODE_API_KEY` from the process. An `env` block in `~/.claude/settings.json` overrides these variables; check with `/status`.

## Known limitations

- Anthropic does not officially support Claude Code with non-Claude models: tool calls, thinking and streaming may fail.
- Custom alias names may fail Claude Code's model validation. Claude-like names already exist via `claude_aliases` in `profiles.yaml` (`claude-opus-5-5`, `claude-sonnet-5-5`, `claude-haiku-5-5`); `config.yaml` is generated, never edit it by hand.
- Per-client virtual keys require Postgres. The MVP uses only the master key.
- OpenCode Go asks for its own user agent and a stable per-conversation `x-opencode-session` header: implemented in `opencode_session.py` (LiteLLM callback, wired in the generated `config.yaml`).
- Go quota limits are shared (monthly; 5h window = 20%, weekly = 50%). The concurrency limit is not documented.
- The proxy listens only on `127.0.0.1`. Never expose it to the internet.

## Next steps

See Phase 2 in [docs/history/PLAN.md](docs/history/PLAN.md#phase-2--automatic-model-selection). Rule-based routing (`auto`) exists; the rest of Phase 2 does not.
