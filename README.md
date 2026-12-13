# model-proxy

## What it is

Local LiteLLM proxy over the OpenCode Go subscription. Exposes `/v1/messages` (Anthropic format) for Claude Code and `/v1/chat/completions` (OpenAI format) for your own agents.
Clients use the `planner`, `executor` and `fast` aliases. For Claude Code there are Anthropic-named aliases: `claude-opus-5-5` (= `planner` = kimi-k3), `claude-sonnet-5-5` (= `executor` = qwen3.8-max), `claude-haiku-5-5` (= `fast` = real Haiku 5.5). Map in `config.yaml`.

## Structure

| Folder / file | What it is |
|---|---|
| `profiles.yaml` | source of truth: models, aliases and profiles |
| `scripts/build_config.py` | generates `config.yaml` and `routing.json` (both out of git) |
| `opencode_session.py`, `routing.py`, `tools_log.py` | proxy hook: session header, off-peak swap, tools log |
| `scripts/` | start, profile switch, smoke test, quota, autostart, `claude-gw.ps1` |
| `tests/` | `.venv\Scripts\python -m unittest discover -s tests` |
| `clients/claude-code/` | Claude Code settings; copy `settings-opencode.example.json` to `settings-opencode.json` and put in the master key |
| `clients/opencode/` | OpenCode CLI config, direct to Go |
| `examples/` | minimal agent with tool calling through the proxy |
| `MODELS.md` | current model policy |
| `docs/research/` | research and benchmarks behind `MODELS.md` |
| `docs/history/` | initial plan and 2026-12-09 summary |

## Status (2026-12-09): working

- `scripts\smoke-test.ps1`: 6/6 tests pass (chat, messages, tool use, streaming).
- Headless Claude Code, via proxy: read and wrote files correctly.
- `~/.claude\settings.json` has **no** `env` block: plain `claude` uses the Anthropic subscription. The proxy is used through the OpenCode chat (VS Code extension) or, on purpose, with `claude --settings`. A global `env` pointing at the proxy silently moves every Claude Code session onto the Go quota (this happened on 2026-12-10 and used the 5 h window).
- Switching tested: see "Switching to the Anthropic subscription".

## Switching models

**Global (every client at once): profiles.** The source is `profiles.yaml`. `config.yaml` is generated from it: do not edit it by hand.

```powershell
.\scripts\switch.ps1 auto     # Ember until 2026-12-15, then Go (on its own, at each start)
.\scripts\switch.ps1 ember    # Muse Ember by default, Go as fallback
.\scripts\switch.ps1 go       # OpenCode Go only
.\scripts\switch.ps1          # regenerates after you edit profiles.yaml
.\scripts\switch.ps1 -Show    # shows the active profile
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

- **Automatic proxy start at login:** run `.\scripts\install-autostart.ps1` once (scheduled task `model-proxy`, hidden, log at `logs\proxy.log`). Remove with `-Uninstall`. Without this the proxy only runs if you run `.\scripts\start.ps1`.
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
- Models: `planner`, `executor`, `fast` (or the Anthropic names)
- API type: Chat Completions (also accepts Anthropic Messages)

Works in chat and agent mode; inline suggestions stay on the Copilot subscription.

## First start (from-scratch setup)

1. Copy `.env.example` to `.env`.
2. Fill in `OPENCODE_API_KEY` and generate `LITELLM_MASTER_KEY` with the command in `.env.example`.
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
- `model`: an alias (`planner`, `executor` or `fast`)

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
| `CLAUDE_CODE_SUBAGENT_MODEL` | `executor` |
| `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` | `1` |
| `CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS` | `1` |

It also removes `ANTHROPIC_API_KEY` and `OPENCODE_API_KEY` from the process. An `env` block in `~/.claude/settings.json` overrides these variables; check with `/status`.

## Known limitations

- Anthropic does not officially support Claude Code with non-Claude models: tool calls, thinking and streaming may fail.
- Custom alias names may fail Claude Code's model validation. If so, rename the aliases in `config.yaml` to Claude-like ids.
- Per-client virtual keys require Postgres. The MVP uses only the master key.
- OpenCode Go asks for its own user agent and a stable per-conversation `x-opencode-session` header: implemented in `opencode_session.py` (LiteLLM callback, wired in the generated `config.yaml`).
- Go quota limits are shared (monthly; 5h window = 20%, weekly = 50%). The concurrency limit is not documented.
- The proxy listens only on `127.0.0.1`. Never expose it to the internet.

## Next steps

See Phase 2 in [docs/history/PLAN.md](docs/history/PLAN.md#phase-2--automatic-model-selection).
