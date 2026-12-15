# Model policy — OpenCode Go

Review: **2026-12-09**; tiers updated **2026-12-10**, checked with our own tasks **2026-12-15** (no change). Review every 2 months or when Go changes its model list.

## How Go counts usage

- The quota is **in dollars**, not in requests: each request costs (tokens × per-1M price). The response carries the cost in `opencode.allowance`, and `GET https://opencode.ai/inference/go/v1/usage` shows the percentage spent.
- Limits: 5 h window = 20% of the month; week = 50% (restarts Monday 00:00 UTC); month = 100%. All models draw on one shared allowance, but each model has its own monthly dollar limit, so the same dollars take a different share. Published plan limits for the basic Go plan (2026-12-10, from `docs/research/opencode-go-models/report.md`): `kimi-k3.1-pro` $60, `step-5` $60 (promotional), `deepseek-v4.1-flash` $100, `hy4-flash` $100, `minimax-m3.1-flash` $20, `minimax-m4`, `glm-5.4` and `gpt-6-luna` $15.
- Cache discount: the docs only publish it for decision models. For chat models it is unconfirmed.

**Consequence:** what spends quota is **price per token × tokens generated**. A strong but verbose model can cost more per task than an expensive but concise one.

## Tiers (proxy aliases)

The table below is the permanent policy (`go` profile in `profiles.yaml`); the second table is `ember-sub`. AA cost/task is what one Artificial Analysis Intelligence Index task costs at list prices, not the Go bill.

| Alias | Claude Code alias | Go model (primary) | Fallbacks | Purpose | AA cost/task |
|---|---|---|---|---|---|
| `planner` | `claude-opus-5-5` | `kimi-k3.1-pro` | `glm-5.4` | planning, orchestrating, reviewing plans, hard bugs | $3.68 |
| `executor` | `claude-sonnet-5-5` | `step-5` | `minimax-m4` | editing code, fixing tests, tool calls | $1.48 |
| `fast` | `claude-haiku-5-5` | `deepseek-v4.1-flash` | `minimax-m3.1-flash` | subagents, codebase search, simple tasks | $0.60 (the Go token price is half the list price) |
| `trivial` | — | `hy4-flash` | `gpt-6-luna` -> `deepseek-v4.1-flash` | titles, summaries, classification, commit messages | n/a |

| Alias | `ember-sub` chain |
|---|---|
| `planner` | `kimi-k3.1-pro` -> `glm-5.4` |
| `executor` | `step-5` -> `minimax-m4` |
| `fast` | `muse-ember` -> `deepseek-v4.1-flash` -> `minimax-m3.1-flash` |
| `trivial` | `muse-ember` -> `hy4-flash` -> `gpt-6-luna` |

A client may also ask for the `auto` alias and let the proxy pick the tier per request (see README, "Letting the proxy choose: `auto`"). It is opt-in and rule-based, not measured against real traffic yet; when in doubt it picks `executor`. The `auto` alias is a model name, not the `auto` profile.

### Extra provider: Meta Model API

| Alias | Model | Provider | Notes |
|---|---|---|---|
| `muse-ember` | `muse-ember-1.1` | Meta Model API (`https://api.meta.ai/v1`) | **Free until 2026-12-15 23:59 PT**; then $0.07 / $0.35 per 1M. 150 RPM and 3M TPM per team. 1M context, tool calling. |

- Spends no Go quota. Needs `META_MODEL_API_KEY` in `.env` (dev.meta.ai → API keys).
- Primary for `fast` and `trivial` in `ember-sub`, and for all four tiers in `ember`. Not used in `go`. Own-task results: see "Own evals" below.
- Alternative: OpenRouter `meta/muse-ember-1.1:free` (20 requests/min, 50/day without credits).
- After 2026-12-15 23:59 PT it is paid ($0.07 / $0.35 per 1M). Whether it stays is decided in `profiles.yaml` (`config.yaml` is generated): `auto` resolves to `ember-sub` until that date, then `go`, checked only when the config is generated at each start or switch. A proxy that keeps running after the date keeps using Ember at the paid price; a pinned profile (`ember`, `ember-sub`) never moves to `go` by itself.

### Why these

| Model | AA Index | Terminal-Bench 4.1 | Tokens/task | $ in/out per 1M |
|---|---|---|---|---|
| kimi-k3.1-pro | 47 | 68.2% | 72k | 2 / 10 |
| minimax-m4 | 47 | 56.1% | 149k | 0.80 / 3.10 |
| glm-5.4 | 42 | 46.5% | 79k | n/a ($5.08/task) |
| step-5 | 40 | 44.4% | 53k | n/a ($1.48/task) |
| deepseek-v4.1-flash | 32 | 28–38% | n/a | 0.30 / 1.20 |
| gpt-6-luna | 28 | 12.6–15.2% | 75k | 0.10 / 0.50 |

Where `docs/research/opencode-go-models/report.md` (2026-12-10) differs from this table or fills a gap: Go prices are `deepseek-v4.1-flash` 0.15 / 0.60 (the table has the AA list price), `step-5` 1.00 / 2.70, `glm-5.4` 1.40 / 4.40, `hy4-flash` 0.07 / 0.281; Terminal-Bench 4.1 for Kimi is 59.7% on the public leaderboard and 68.2% on the AA page; GLM-5.4 is 44.2% on the public leaderboard.

- **Kimi vs GLM:** the original Kimi K3 (the former `planner`) is weak and discontinued (AA 17, TB 23%), and GLM-5.4 was better than it. But **Kimi K3.1 Pro** beats GLM-5.4 on the index (47 vs 42), on Terminal-Bench (68% vs 46%) and on AutomationBench (73 vs 69), and spends less per task ($3.68 vs $5.08).
- **qwen3.8-max** (former `executor`): no AA data, and a single Terminal-Bench result of 27%. Replaced.
- **claude-haiku-5-5** (former `fast`): very verbose (226k tokens/task) and weak at agentic tasks. Replaced.

### Own evals (2026-12-15)

Tasks from `evals/`, run through the proxy with `--max-tokens 32000 --concurrency 4`. Cost is the Go price per attempt.

**Execution**: 11 tasks, graded by hidden tests.

| Model | Passed | Median time | Cost per attempt | What failed |
|---|---|---|---|---|
| `step-5` | 32/33 | 78 s | $0.031 | `code-commit-clean` once |
| `deepseek-v4.1-flash` | 30/33 | 90 s | $0.007 | `code-commit-clean` every time |
| `muse-ember` | 30/33 | 67 s | free at the time | `code-shell-split` twice, `code-commit-clean` once |
| `minimax-m4` | 10/11 (one repeat) | 204 s | $0.058 | `code-commit-clean` once |

Every `code-commit-clean` failure was an answer that never arrived: five of the six hit the token limit while still reasoning, and one came back empty.

**Planning**: 4 tasks, 3 repeats, graded by fixed checks and by `muse-ember` as judge.

| Model | Passed | Median time | Cost per attempt |
|---|---|---|---|
| `kimi-k3.1-pro` | 11/12 | 69 s | $0.076 |
| `deepseek-v4.1-flash` | 11/12 | 88 s | $0.004 |
| `glm-5.4` | 10/12 | 55 s | $0.027 |
| `step-5` | 9/12 | 63 s | $0.023 |

Five of the seven planning failures come from one strict check in `plan-alias-endpoint`: the endpoint step must wait for the generator step. Building both at the same time against an agreed format is defensible, and without that check the four models would reach at most 11 or 12 out of 12 (those plans never went to the judge).

What this supports:

- `step-5` stays first in `executor`, and using `deepseek-v4.1-flash` there off-peak is reasonable: close results for about a quarter of the cost.
- `minimax-m4` works as a fallback, but it was the slowest and the most expensive of the execution models.
- The planning tasks are too easy to rank planners. `planner` stays as it is, based on the public benchmarks above.

Limits: few tasks, all taken from this project and its VS Code extension, and differences of one or two passes are noise. Some graders were corrected after a first run rejected valid answers. The rename task and all planning tasks were then run again, and only the new runs count here.

## Rules for saving quota

1. **Use `executor` by default.** `planner` is only for planning or when `executor` fails twice.
2. **Subagents and background tasks always use `fast` or `trivial`.** Never `planner`.
3. **Client:** the OpenCode CLI is the lightest (about 24 thousand characters of system prompt and tools, against 78 thousand in Claude Code). Claude Code via the proxy is the heaviest: use it only when you need it.
4. **Copilot BYOK:** inline suggestions, next-edit and semantic search run on Copilot and spend no Go quota. Leave `chat.utilityModel` and `chat.utilitySmallModel` empty, so titles and commits stay on Copilot.
5. **Short sessions.** Compact the context early, because each step resends the whole context.
6. **Do not use** (high cost for what they give): `gemini-4-argon` ($7.06/task), `grok-4.7` ($7.77), `kimi-k3` (discontinued), `deepseek-v4-pro` (AA 23), `claude-haiku-5-5`, `mimo-v2.6-flash` (59 min/task), `minimax-m3` (returns `<think>` as text).
7. **Allowlist:** the proxy only serves the models in `config.yaml`. A model not listed there cannot be used through it.

## Applying the policy per client

- **Proxy (your own agents, Copilot, Claude Code):** change models in `profiles.yaml` and run `.\scripts\switch.ps1` (it regenerates `config.yaml` and restarts the proxy).
- **Claude Code:** `claude --settings <repo>\clients\claude-code\settings-opencode.json`. The default model is `claude-sonnet-5-5` (= `executor`) and subagents use `claude-haiku-5-5` (= `fast`).
- **OpenCode CLI:** copy `clients\opencode\opencode.json` to the project root, or to `~/.config/opencode/opencode.json` if you want it global. That file goes direct to Go with fixed models (`minimax-m4`, `gpt-6-luna` for small, `kimi-k3.1-pro` for plan), so it does not follow the profile, fallbacks or off-peak swap. Confirm the `opencode-go/` prefix with `opencode models` (it may differ).
- **Copilot (VS Code):** Custom Endpoint `http://127.0.0.1:4000/v1` with the `executor`, `fast`, `planner` and `trivial` models. Pick `executor` in chat and leave the utility models empty.

## Uncertainties

- There is no Aider, SWE-bench Verified, LiveCodeBench or BFCL data for these models. The rankings come from Artificial Analysis and Terminal-Bench.
- In AA, `deepseek-v4.1-flash` appears as "V4.1 Flash 1017". It may not be exactly the same version as Go's.
- Go may weight models differently from AA's price list. Confirm in the Go Console.
- The own evals are small (see "Own evals"): they show that a model is good enough for a tier, not which of two close models is better.

## Sources

- Artificial Analysis: https://artificialanalysis.ai/leaderboards/models and the `/models/kimi-k3-1-pro`, `/glm-5-4`, `/minimax-m4`, `/qwen4-max`, `/gemini-4-argon`, `/claude-haiku-5-5`, `/step-5`, `/kimi-k3`, `/deepseek-v4-pro` pages
- Terminal-Bench: https://benchlm.ai/benchmarks/terminal-bench
- OpenCode Go: https://opencode.ai/docs/en/go/ and https://opencode.ai/docs/console/go/
- Tokens per client: https://dev.to/larsderidder/five-clis-walk-into-a-context-window-1c5a and https://code.visualstudio.com/blogs/2026/06/17/improving-token-efficiency-in-github-copilot
- Copilot BYOK: https://code.visualstudio.com/docs/agent-customization/model-providers
- Meta Model API: https://dev.meta.ai/docs/pricing-rate-limits and https://dev.meta.ai/docs/muse-ember

## DeepSeek off-peak (2026-12-10)

Go charges double for DeepSeek V4.1 Flash on weekdays, UTC, from 01:00 to 04:00 and from 06:00 to 10:00. Outside those hours, `executor` (and `claude-sonnet-5-5`) switches to using DeepSeek first, with Step 5 and MiniMax M4 as backup. At peak hours the profile's normal order applies.

- Configuration: `offpeak` block in `profiles.yaml`.
- Logic: `routing.py` (peak window and group choice); the `opencode_session.py` hook swaps `executor` for `executor@offpeak` on each request, without restarting the proxy.
- `build_config.py` generates the `@offpeak` groups in `config.yaml` and the `routing.json` the hook reads.
- See what is in use now and why: `.\scripts\switch.ps1 -Show`.
- The proxy log shows `[routing] executor -> executor@offpeak` whenever the swap happens.

Also on this date, from the `docs/research/opencode-go-models/report.md` report (validated against the Go endpoint): executor `[step-5, minimax-m4]` ($60 quota against $15) and `hy4-flash` on trivial (the cheapest in the catalog, $0.07/$0.281, $100 quota).

## Tools sent by each client (2026-12-10)

The proxy logs which tools the client (Claude Code, OpenCode, etc.) sent for each model. It shows, in real time, what each client puts at the model's disposal on each request — in both `/v1/chat/completions` (OpenAI format) and `/v1/messages` (Anthropic format), with names already translated to a single list.

- The line appears in `logs/proxy.log` once per session and model and only reappears when the tool set changes; repeating the same request adds no noise.
- Format: `[tools] executor (3): Read, Edit, Bash`. With zero tools it is `[tools] executor (0): no tools`.
- The model is the alias as the client requested it; when there is an off-peak swap it shows next: `[tools] executor -> executor@offpeak (3): ...`.
- With more than 40 tools the list is truncated and the line ends in `..., (+N more)`, with the total in parentheses counting all of them.
- Logic: `tools_log.py` (extracts and formats the names, no LiteLLM); the `opencode_session.py` hook only prints the line when the set changes.
- See the latest lines: `Select-String -Path .\logs\proxy.log -Pattern '\[tools\]' | Select-Object -Last 20`
- Watch live: `Get-Content .\logs\proxy.log -Wait | Select-String '\[tools\]'`
