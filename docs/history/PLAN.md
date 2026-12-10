# model-proxy — Plan

Local proxy that uses the **OpenCode Go** subscription as an LLM provider and exposes:

- `/v1/messages` (Anthropic format), for **Claude Code**;
- `/v1/chat/completions` (OpenAI format), for your **own agents**.

Base: **LiteLLM Proxy** (Python 3.12, no Docker; the current environment has neither `uv` nor `docker`).

---

## Running with subagents

**Rule:** independent tasks run in parallel, each in a subagent. The main agent only orchestrates: splits the work, joins the results, decides and validates.

**Models allowed for subagents:** at most **Sonnet**. Never use Opus or any model above Sonnet in a subagent.

- `haiku`: simple research, doc reading, mechanical files (boilerplate, `.gitignore`, `.env.example`).
- `sonnet`: code with logic (hooks, eval scripts), research synthesis, review.
- When launching a subagent, pass `model` explicitly. Do not trust the default, which may inherit a model above Sonnet. Do not use `subagent_type: "fork"`, because it ignores `model` and inherits the main agent's model.

**Delegation rules:**

- Each subagent gets a self-contained prompt: goal, files it may touch, output format and done criterion.
- Two concurrent subagents never edit the same file.
- A task that depends on another's result waits for it. It is not launched in parallel.
- Outputs return to the main agent as short summaries (facts, paths, decisions), not as dumps.
- Credential actions (creating the subscription, generating keys) stay with the user, never with a subagent.

---

## Phase 1 — MVP: Claude Code + shared endpoint

**Goal:** Claude Code works through the proxy, and any agent consumes the same endpoint with one key.

### 1.1 Structure

```
<repo>\
├─ PLAN.md
├─ README.md            # how to start and connect clients
├─ .env                 # OPENCODE_API_KEY, LITELLM_MASTER_KEY (out of git)
├─ .env.example
├─ .gitignore           # .env, .venv, logs
├─ requirements.txt     # litellm[proxy] with a pinned version
├─ config.yaml          # model_list + LiteLLM settings
├─ scripts\
│  ├─ start.ps1         # activates the venv, loads .env and starts on port 4000
│  ├─ claude-gw.ps1     # sets ANTHROPIC_* and launches `claude`
│  └─ smoke-test.ps1    # tests /v1/models, /v1/chat/completions and /v1/messages
└─ examples\
   └─ agent_openai.py   # minimal agent with the OpenAI SDK pointed at the proxy
```

### 1.2 Steps

1. Create the OpenCode Go subscription and generate the API key at `opencode.ai/auth` (Console). A Zen key will not do.
2. Confirm the current base URL in Go's official docs. Sources disagree between `https://opencode.ai/zen/go/v1` and `https://opencode.ai/inference/go/openai/v1`. Test with `curl <base>/models -H "Authorization: Bearer $KEY"`.
3. Record, for each model, which endpoint it uses (`/chat/completions`, `/messages` or `/responses`). This defines the LiteLLM prefix (`openai/…` or `anthropic/…`). Also confirm whether the native `opencode_go/` provider exists in LiteLLM.
4. `python -m venv .venv` e `pip install -r requirements.txt`.
5. Write `config.yaml` with 1–2 models and stable aliases (`planner`, `executor`, `fast`). Clients only know the aliases, never the real model name. This prepares Phase 2.
6. Define `LITELLM_MASTER_KEY`. Per-client *virtual keys* require Postgres, so the MVP uses only the master key. Virtual keys come after the MVP.
7. Write `claude-gw.ps1`:
   - `ANTHROPIC_BASE_URL=http://localhost:4000`
   - `ANTHROPIC_AUTH_TOKEN=<master key>`
   - `ANTHROPIC_MODEL=planner` and `ANTHROPIC_DEFAULT_OPUS_MODEL=planner`
   - `ANTHROPIC_DEFAULT_SONNET_MODEL=executor`
   - `ANTHROPIC_DEFAULT_HAIKU_MODEL=fast` (`ANTHROPIC_SMALL_FAST_MODEL` is deprecated)
   - `CLAUDE_CODE_SUBAGENT_MODEL=executor`
   - `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` e `CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS=1`
8. Smoke test: an OpenAI call, an Anthropic call and a short Claude Code session with tool calls (read a file and edit it).
9. LAN exposure (optional): bind to `0.0.0.0` only if the proxy must be used from another machine. In that case, require virtual keys and open the firewall only to the local network. Never expose to the internet.

### 1.2.1 Parallelising Phase 1

| Batch | Parallel subagents | Model | Depends on |
|---|---|---|---|
| A — research | (a) current base URL + Go endpoint per model, in the official docs · (b) `opencode_go/` provider in LiteLLM + `/v1/messages` translation, in the LiteLLM docs · (c) Claude Code `ANTHROPIC_*` variables for gateways | haiku | — |
| B — scaffolding | (a) `.gitignore`, `.env.example`, `requirements.txt` · (b) `scripts/start.ps1` + `scripts/claude-gw.ps1` · (c) `scripts/smoke-test.ps1` · (d) `examples/agent_openai.py` | haiku (a), sonnet (b–d) | A |
| C — config | `config.yaml` + `README.md` | sonnet | A, B |
| D — validation | smoke test + Claude Code session | main agent | user with key, C |

Step 1 (subscription and key) is the user's and can run in parallel with batch A.

### 1.3 "Done" criteria

- `claude` starts via `claude-gw.ps1` and completes a task with file editing.
- `examples/agent_openai.py` answers through `http://localhost:4000/v1`.
- No key appears in code; only in `.env`.

### 1.4 Risks

- Tool calling of open models weaker than Claude's. Mitigate by picking the model with the best agentic score (see 2.1).
- Go subscription usage limits. Enable `max_parallel_requests` and a per-key rate limit in LiteLLM.
- Anthropic↔OpenAI translation: thinking blocks, cache and images may fail. Test each one.

---

## Phase 2 — Automatic model selection

**Goal:** each request goes to the right model (planning/orchestrating or executing) without the client choosing.

### 2.1 Research: best model for planning and for executing

**Method (repeat every ~2 months, because Go's models change):**

1. **Inventory:** list the models available on Go (`/models`), with maximum context, endpoint and relative quota cost.
2. **Public benchmarks**, by role:

   | Role | What to measure | Sources |
   |---|---|---|
   | Plan/orchestrate | long reasoning, decomposition, multi-step tool use | SWE-bench Verified/Pro, Terminal-Bench, τ²-bench, Aider Polyglot (architect mode), Artificial Analysis Intelligence Index |
   | Execute | correct code editing, speed, cost, valid tool calls | Aider Polyglot (edit format %), LiveCodeBench, BFCL (function calling), Artificial Analysis (tokens/s, price) |

   Other sources: OpenRouter rankings (real use in coding agents), LMArena WebDev and the OpenCode models page.
3. **Your own eval, the decisive criterion.** Create `evals/` with 10–20 real tasks from your projects, for example:
   - planning: "draw up a plan for feature X" (graded by rubric);
   - execution: "apply this diff", "fix this test" (graded by passing tests).

   Run each model through the proxy (temporary aliases) and measure success rate, invalid tool calls, p50/p95 latency and tokens spent. Suggested tool: `promptfoo`, or a simple Python script using LiteLLM logs.
4. **Decision:** record in `MODELS.md` a table with the winner per role, a fallback and the evaluation date.

### 2.2 Routing

Build a layered progression, from simplest to smartest:

1. **Static by alias.** The client asks for `planner` or `executor`. This already works after Phase 1.
2. **Rules.** A LiteLLM `async_pre_call_hook` (`router_hook.py`) picks the model by heuristic: context size, presence of tools, words like "plan"/"design" vs "edit"/"fix", and whether the request comes from Claude Code's subagent.
3. **Classifier with Jev (TypeSafe AI).** See 2.3.
4. **Fallbacks.** Use LiteLLM's `fallbacks` and `context_window_fallbacks`. If a model fails or overflows the context, the request moves to the next one.

### 2.3 Integrating Jev (TypeSafe AI)

**What it is:** a "decision model" (System One). It generates no text. It receives a state (text/JSON) plus typed questions and returns structured values with probabilities. It is cheap and low-latency, so it works well as a **router**, not as a response model.

**Access:** early access at `console.typesafe.ai`. Endpoint `POST https://api.typesafe.ai/v1/systemone`, model `jev-latest`, SDKs on pip and npm. Also listed on Cloudflare Workers AI and the Vercel AI Gateway.

**Planned use:**

1. Inside `router_hook.py`, send Jev a summary of the request: last user message, number of tools, context size and truncated system prompt.
2. Ask typed questions, for example:
   - `task_type: enum[plan, orchestrate, execute, trivial]`
   - `complexity: enum[low, medium, high]`
   - `needs_long_context: bool`
3. Map to an alias. For example: `plan|orchestrate` or `high` goes to `planner`; `execute` goes to `executor`; `trivial` goes to `fast`.
4. If confidence is below a threshold (e.g. 0.7), or if Jev fails or exceeds 300 ms, use the layer-2 rules. Jev never blocks a request.
5. Optional: use Jev as a **checker** of executor outputs (e.g. "does the diff satisfy the request? bool") to decide on a retry with `planner`.

**To validate before integrating:**
- Exact request/response format and prices in the official docs (sources disagree on details).
- Real latency from Portugal.
- Privacy: Jev receives code excerpts. Send only summaries, and never secrets or `.env`.
- Maturity: the product is recent (launched Sep/2026) and has no compliance certifications. Use only in personal projects.

**Measure:** compare Jev routing, rules-only and static-only in the 2.1 eval (success, cost, latency).

### 2.3.1 Parallelising Phase 2

| Batch | Parallel subagents | Model | Depends on |
|---|---|---|---|
| E — research | (a) benchmarks for planning/orchestrating · (b) benchmarks for executing · (c) Jev official docs (API, prices, latency, privacy) · (d) Go model inventory | haiku (d), sonnet (a–c) | Phase 1 |
| F — eval | (a) write the `evals/` tasks · (b) runner script + metrics | sonnet | E |
| G — run eval | 1 subagent per candidate model, all through the proxy | haiku | F |
| H — routing | (a) `router_hook.py` with rules · (b) Jev client + fallback | sonnet | E(c), G |
| I — decision | join results, write `MODELS.md`, choose the routing | main agent | G, H |

Batch G respects the Go subscription limits: cap concurrency so as not to exhaust the quota.

### 2.4 "Done" criteria

- Claude Code with `ANTHROPIC_MODEL=auto` works, and the logs show the chosen model per request.
- Automatic routing has an eval success rate equal or better than the fixed alias, with less quota spent.
- The fallback works with Jev off.

---

## Next step

Run Phase 1, steps 1–3 (key, base URL and endpoints per model). Everything else depends on this.
