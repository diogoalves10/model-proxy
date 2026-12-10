# OpenCode Go catalog — December/2026

Investigation date: 2026-12-10. Scope: only models reachable via the OpenCode Go subscription (provider `opencode-go/`), not standalone Zen (Console pay-as-you-go, provider `opencode/`). Primary sources: official Go/Console docs, the Go Console page, the public endpoint `GET https://opencode.ai/inference/go/v1/models` (37 entries on 2026-12-10). Artificial Analysis consulted only to corroborate the existence/context of some models; the Go prices below are official OpenCode prices.

General uncertainty: the docs explicitly say "See the current list of models… It may change as we test and add new ones" and "Usage limits may change" — [Go docs](https://opencode.ai/docs/console/go/). Dec/2026 prices/quotas may diverge within weeks. Record the collection date in any later citation. Without authenticated Console access: per-request limits (rpm/tpm) are unpublished — see Gaps.

## Which models are listed on opencode.ai/docs/en/go/ and the Go console today?

### Takeaway
37 IDs on the Go endpoint: 31 chat (27 paid with USD quota + 4 unlimited free) + 3 decision + 3 embedding. The public Go Console lists "30 models" — those are the 27 paid + 3 free (Beam/Iceman/SubQ); Muse Ember 1.1 Free and the decision/embedding ones do not appear in that chat table, only on the endpoint/docs.

### Cited Findings
- Go Console: "30 models", table with 27 paid models + Beam Contributor, Iceman Contributor Free, SubQ Savant 1.4 Free (∞) — [Go Console](https://opencode.ai/console/go)
- Go endpoint: 37 models (31 chat, 3 decision, 3 embedding) — retrieved on 2026-12-10 from `https://opencode.ai/inference/go/v1/models`; the docs confirm the endpoint as the complete source with `go.monthly_usage` — [Model list API](https://opencode.ai/docs/console/api/models/); raw JSON saved in `go_models_raw.json` alongside these notes.
- Go docs state: "See the current list of models" in the Console; OpenCode format `opencode-go/<model-id>` — [Go docs](https://opencode.ai/docs/console/go/)
- Plans: Go $10/month, Go Plus $40/month, Go Teams $20/member/month (Teams = Go + $5 on each monthly limit) — [Go docs](https://opencode.ai/docs/console/go/); [Go Console](https://opencode.ai/console/go)
- Default privacy restrictions: training endpoints blocked; Europe & US regions (Global only in workspaces with no saved settings, for requests from China); DeepSeek V4.x and LongCat 2.5 require Global; Muse Spark Contributor and Beam require "Allow paid endpoints that train" — [Go docs](https://opencode.ai/docs/console/go/)

Paid chat models (27) — see the full table in the Price/Context section. Unlimited free on Go (4 on the endpoint): `beam-contributor`, `iceman-contributor-free`, `subq-savant-1.4-free`, `muse-ember-1.1-free` — the first 3 are ∞ in the Console; Muse Ember only on the endpoint/docs (release 2026-12-09) — [Go Console](https://opencode.ai/console/go); endpoint 2026-12-10.

Decision (3): `jev-1.14`, `gemini-decision-1`, `gpt-6-luna-decision`. Embedding (3): `text-embedding-3-small`, `qwen3-embedding-8b`, `gemini-embedding-2` — [Go docs](https://opencode.ai/docs/console/go/)

### Inferences
- The Console's "30 models" ≠ the Go universe: 30 = featured chat (excludes the recent Muse Ember Free, 3 decision, 3 embedding). Billable/endpoint total = 37.
- Go today is not open-weight only: it includes proprietary GPT-6 Luna, GPT-5.6 Luna, Grok 4.7, Claude Haiku 5.5, Gemini 4 Argon, Muse Spark Contributor — contrary to its historic open-models positioning.

### Gaps
- No Console login: per-workspace/region visibility unconfirmed (DeepSeek/LongCat Global, Spark/Beam training opt-in, Beam-blocked countries). Based only on public docs.

## Input/output price per 1M where published; with a dollar quota, what is the implicit cost?

### Takeaway
Go does not charge per individual token: it charges a shared USD "allowance" quota. Each model has a list price $/1M (the same as Zen/Console for most) and a monthly USD limit per plan; real use = tokens × price ÷ the model's monthly limit. A $10 Go in practice buys $15–$200 of "list usage" depending on model (1.5×–20× subsidy); a $40 Go Plus buys $60–$400.

### Cited Findings
- "Token prices are per 1M tokens and are the same for Go, Go Plus, and Go Teams"; official example: $1.50 on a $15 model = 10% allowance; $6 on a $60 model = 10% — [Go docs](https://opencode.ai/docs/console/go/)
- Limits: 5h = 20% monthly, weekly = 50% (reset Mon 00:00 UTC), monthly reset per billing cycle; switching models draws from the same allowance; the response carries `opencode.allowance` — [Go docs](https://opencode.ai/docs/console/go/)
- Decision/embedding at list price with no discount: monthly = price paid ($10 Go / $40 Plus / $15 Teams) — [Go docs](https://opencode.ai/docs/console/go/)
- Extra Usage: after the limit, falls back to the Console pay-as-you-go balance if enabled; Teams starts ON — [Go docs](https://opencode.ai/docs/console/go/)
- Billing: Go/Plus 3m −5%, 6m −7.5%, 12m −10% (Go 12m $108 = $9/month; Plus 12m $432 = $36/month); Teams monthly only — [Go docs](https://opencode.ai/docs/console/go/)
- List prices $/1M (input/output, cache read/write) from the Go endpoint 2026-12-10 — table below; divergences vs the Zen Console flagged.

| Model ID | Input $ | Output $ | Cache R $ | Cache W $ | Go $/month* | Plus $/month* | Teams $/month* |
|---|---|---|---|---|---|---|---|
| kimi-k3 | 3.00 | 15.00 | 0.30 | 3.00 | 15 | 60 | 20 |
| gemini-4-argon | 4.00 | 20.00 | 0.20 | — | 15 | 60 | 20 |
| qwen3.8-max | 2.00 | 6.00 | 0.25 | 2.50 | 15 | 60 | 20 |
| grok-4.7 | 2.00 | 6.00 | 0.50 | — | 15 | 60 | 20 |
| glm-5.4 | 1.40 | 4.40 | 0.26 | — | 15 | 60 | 20 |
| qwen4-max | 1.50 | 4.50 | 0.075 | 1.875/3.00† | 15 | 60 | 20 |
| kimi-k3.1-pro | 2.00 | 10.00 | 0.20 | 2.00 | 60 | 120 | 65 |
| minimax-m4 | 0.80 | 3.10 | 0.05 | — | 15 | 60 | 20 |
| deepseek-v4-pro | 0.66 | 1.98 | 0.022 | — | 15 | 60 | 20 |
| step-5 | 1.00 | 2.70 | 0.10 | — | 60 | 180 | 65 |
| gpt-5.6-luna | 0.20 | 1.20 | 0.02 | 0.25/0.50† | 15 | 60 | 20 |
| glm-5.3 | 1.40 | 4.40 | 0.26 | — | 200 | 400 | 205 |
| hy4 | 0.834 | 2.501 | 0.042 | — | 60 | 240 | 65 |
| minimax-m3 | 0.30 | 1.20 | 0.06 | — | 60 | 180 | 65 |
| mimo-v2.6-pro | 0.435 | 0.87 | 0.0036 | — | 15 | 60 | 20 |
| claude-haiku-5-5 | 0.10 | 0.50 | 0.01 | 0.125 | 15 | 60 | 20 |
| minimax-m3.1-flash | 0.15 | 0.60 | 0.015 | — | 20 | 80 | 25 |
| gpt-6-luna | 0.10 | 0.50 | 0.01 | 0.125/0.25† | 15 | 60 | 20 |
| qwen3.7-plus | 0.40 | 1.60 | 0.04 | 0.50 | 60 | 180 | 65 |
| qwen3.8-flash | 0.15 | 0.47 | 0.016 | 0.20 | 30 | 90 | 35 |
| glm-5.3-flash | 0.15 | 0.50 | 0.03 | — | 60 | 180 | 65 |
| longcat-2.5 | 0.30 | 1.20 | 0.006 | 0 | 60 | 240 | 65 |
| mimo-v2.6-flash | 0.14 | 0.28 | 0.0028 | — | 60 | 120 | 65 |
| deepseek-v4.1-flash | 0.15 | 0.60 | 0.003 | — | 100 | 200 | 105 |
| muse-spark-1.2-contributor | 0.10 | 0.20 | 0.002 | — | 60 | 120 | 65 |
| muse-spark-1.3-contributor | 0.10 | 0.20 | 0.002 | — | 60 | 120 | 65 |
| hy4-flash | 0.07 | 0.281 | 0.003 | — | 100 | 200 | 105 |
| beam-contributor | 0 | 0 | 0 | — | ∞ | ∞ | — |
| iceman-contributor-free | 0 | 0 | 0 | — | ∞ | ∞ | — |
| subq-savant-1.4-free | 0 | 0 | 0 | — | ∞ | ∞ | — |
| muse-ember-1.1-free | 0 | 0 | 0 | — | free‡ | free‡ | free‡ |
| jev-1.14 (decision) | 0.042 | 0 | — | — | 10 | 40 | 15 |
| gemini-decision-1 | 0.10 | 0 | — | — | 10 | 40 | 15 |
| gpt-6-luna-decision | 0.10/0.20§ | 0 | 0.01/0.02 | 0.125/0.25 | 10 | 40 | 15 |
| text-embedding-3-small | 0.02 | 0 | — | — | 10 | 40 | 15 |
| qwen3-embedding-8b | 0.01 | 0 | — | — | 10 | 40 | 15 |
| gemini-embedding-2 | 0.20 | 0 | — | — | 10 | 40 | 15 |

\* "Go $/month" = nominal monthly_usage (the list-price value that consumes 100% of the allowance if used only on that model), not the price paid. † cache write tiered by TTL (30m/12h OpenAI; 5m/1h Qwen). § ≤/>272K tokens. ‡ free tier with its own daily limit (Zen docs), ∞ unconfirmed on the Go Console.

Price sources: Go endpoint 2026-12-10 (`cost.text`); monthly values: endpoint `go.monthly_usage` + Console (Go/Plus match; Teams = Go+$5 confirmed on the endpoint). Console requests/5h estimates (Go): Kimi K3 98, Gemini Argon 142, Qwen3.8 Max 162, Grok 4.7 169, GLM-5.4 198, Qwen4 Max 463, K3.1 Pro 588, M4 790, DS V4 Pro 1,040, Step5 1,700, Luna 5.6 2,050, GLM-5.3 2,640, Hy4 2,710, M3 3,210, MiMo Pro 3,260, Haiku 3,850, M3.1F 3,880, GPT6 Luna 4,230, Qwen3.7P 4,310, Qwen3.8F 5,400, GLM-F 6,320, LongCat 11,400, MiMo Flash 30,100, DS Flash 43,300, Spark C 45,300, Hy4 flash 60,700 — [Go Console](https://opencode.ai/console/go). 5h = 20% monthly: requests/month ≈ 5× requests/5h under uniform use.

Go endpoint vs Zen Console (pay-as-you-go) divergences: GLM-5.3/DeepSeek V4.1 Flash on Zen with a promotional 60% off (GLM $0.56/$1.76; DS Flash $0.12/$0.48) vs the Go endpoint's full list $1.40/$4.40 and $0.15/$0.60 — contradicting "same price" if the Zen discount is temporary/an effective price; both DeepSeek with a ×2 multiplier Mon–Fri 01–04 and 06–10 UTC on the Go endpoint — [Console models](https://opencode.ai/docs/console/models/); Go endpoint 2026-12-10.

### Inferences
- Implicit Go subsidy ($10): 1.5× on the $15 models (Kimi K3, Argon, Grok, Haiku, Lunas, Qwen Max, M4, DS Pro, MiMo Pro, GLM-5.4), 2× K3.1 Pro/MiMo Flash/Spark C, 3× Qwen3.8 Flash, 6–10× cheap Flash models, 20× GLM-5.3 ($200). Plus ($40) is typically 4× Go on $15→$60, but only 2×–3× on some (GLM-5.3 400=2×, Step5/M3 180=3×, K3.1 120=2×) — Plus is not a uniform ×4.
- "Implicit cost per 1M" on a plan = list price ÷ (monthly÷price paid): e.g. GLM-5.3 on Go effectively costs list/20; Kimi K3 list/1.5. Compare Go models by monthly limit, not by list.
- No published rpm/tpm: throughput is limited by the USD allowance (20%/50%/100%), not tokens/min. Console estimates assume a typical Go request pattern (lots of cache read) and vary with mix.

### Gaps
- Rpm/tpm per model/plan: no official source found (docs, Console, the endpoint's `limit` only carries context/output). Likely an opaque anti-abuse rate limit, not an SLA.
- Beam/Iceman/SubQ ∞: real anti-abuse limits unpublished; the Console's "∞" may not be literally unlimited.
- Effective Extra Usage/Zen price on promo models (GLM/DS 60% off, Gemini Flash 50% until 2026-12-31) can change the Go quota if the list changes.

## Context window per model

### Takeaway
1M-token standard across almost all paid chat; Grok 4.7 the exception (500K), Iceman Free 262K, SubQ Free 4M (outlier). Decision/embedding much smaller.

### Cited Findings
- `limit.context`/`limit.output` from the Go endpoint 2026-12-10 (total context combines input+output — [Model list API](https://opencode.ai/docs/console/api/models/)):

| Model ID | Context | Max output |
|---|---|---|
| kimi-k3, kimi-k3.1-pro | 1,048,576 | 1,048,576 |
| gemini-4-argon | 1,048,576 | 65,536 |
| qwen3.8-max, qwen4-max*, qwen3.7-plus, qwen3.8-flash | 1,000,000 | 131,072 (Qwen4 262,144; Qwen3.7P 65,536) |
| grok-4.7 | 500,000 | 500,000 |
| glm-5.3, glm-5.4, glm-5.3-flash | 1,000,000 | 131,072 |
| minimax-m4 | 1,000,000 | 262,144 |
| minimax-m3, minimax-m3.1-flash | 1,000,000 | 131,072 / 524,288 |
| deepseek-v4-pro, deepseek-v4.1-flash | 1,000,000 | 384,000 |
| step-5 | 1,000,000 | 65,536 |
| gpt-5.6-luna, gpt-6-luna | 1,050,000 | 128,000 |
| hy4, hy4-flash, mimo-v2.6-pro/flash, muse-spark-*-contributor, beam-contributor, muse-ember-1.1-free | 1,048,576 | 65,536–270,000 (Ember 270K) |
| longcat-2.5 | 1,000,000 | 262,144 |
| claude-haiku-5-5 | 1,000,000 | 128,000 |
| iceman-contributor-free | 262,144 | 131,072 |
| subq-savant-1.4-free | 4,194,304 | 4,194,304 |
| jev-1.14 | 64,000 | — |
| gemini-decision-1 | 262,144 | — |
| gpt-6-luna-decision | 1,050,000 | 128,000 |
| text-embedding-3-small, gemini-embedding-2 | 8,192 | 0 |
| qwen3-embedding-8b | 32,768 | 0 |

Single source: `limit` on the Go endpoint (raw JSON alongside). Artificial Analysis corroborates the 1M/4M existence for several (e.g. Muse Ember 1.1, DeepSeek V4.1 Flash 1017) but does not replace the endpoint — [Artificial Analysis](https://artificialanalysis.ai/models).

### Inferences
- Context does not differentiate Go cost: 1M models with a $15 monthly (K3) vs $200 (GLM-5.3) — quota, not window, is the scarce resource.
- SubQ 4M free is the only >1.05M; useful for long-context tasks, but free/limited-time, with no guarantee.

### Gaps
- Effective context via API translation (OpenCode translates protocols) may be smaller than native in some harnesses; undocumented model by model.

## Any recent change vs Dec/2025? New models?

### Takeaway
Radical change in 2026: from 14 open-weight $10-beta models (May/2026 snapshot, single $60 quota) to 37 IDs, 3 plans, per-model quotas and proprietary models inside Go. No Wayback snapshot for Dec/2025 — a direct Dec/2025 comparison is unverifiable; inference from endpoint release_dates (all current Go chat models released ≥2026-04-24).

### Cited Findings
- Wayback snapshot 2026-05-04 of the Go page (oldest available; no Dec/2025–Feb/2026 snapshot found via CDX): "$5 first month, then $10/month… currently in beta"; 14 models: GLM-5, GLM-5.1, Kimi K2.5, K2.6, MiMo-V2-Pro, MiMo-V2-Omni, MiMo-V2.5-Pro, MiMo-V2.5, MiniMax M2.5, M2.7, Qwen3.5 Plus, Qwen3.6 Plus, DeepSeek V4 Pro, DeepSeek V4 Flash; single limits 5h $12 / weekly $30 / monthly $60 — [Wayback 2026-05-04](http://web.archive.org/web/20260504120830/https://opencode.ai/docs/en/go/) (direct: https://web.archive.org/web/20260504120830/https://opencode.ai/docs/en/go/)
- Dec/2026: Go $10 / Plus $40 / Teams $20-member plans; 3/6/12m billing with discount; per-model quotas ($15–$200); 5h=20%, weekly=50% — [Go docs](https://opencode.ai/docs/console/go/)
- Endpoint release dates (Nov–Dec/2026, "New" in the Console): LongCat-2.5 2026-11-02, Hy4 2026-11-04, Gemini Decision 1 2026-11-11, Qwen4 Max 2026-11-16, Hy4 flash + Step 5 2026-11-30, Beam Contributor 2026-12-01, GLM-5.4 + MiniMax M4 2026-12-03, SubQ Savant 2026-12-06, Muse Ember 1.1 Free 2026-12-09 — endpoint 2026-12-10; the Console tags "New/New Limited time" on GLM-5.4, M4, Step 5, Hy4 flash, Beam, SubQ — [Go Console](https://opencode.ai/console/go)
- 2026 Zen deprecations relevant to old Go: Kimi K2.7 Code 2026-12-01, LongCat-2.0 2026-11-22, GLM-5.2/5.1 2026-11-19, DeepSeek V4 Flash 2026-10-26, GLM-5 2026-05-14, Kimi K2.5 2026-08-05, MiniMax M2.5 2026-08-05, GLM-4.7/4.6 and MiniMax M2.1 Mar/2026, Qwen3 Coder 480B 2026-02-06 — [Console models](https://opencode.ai/docs/console/models/)
- The OpenCode changelog for Dec/2026 records only model consumption (e.g. Go usage under /usage, decision fallbacks), with no Go catalog announcement as a feature — [Changelog](https://opencode.ai/changelog)

### Inferences
- vs Dec/2025 (inferred, not observed): Go was born open-only and beta; Dec/2026 is mainstream multi-plan with American proprietary models inside (OpenAI Luna, Anthropic Haiku, Google Argon, xAI Grok, Meta Spark/Ember) — breaking the current docs' "open coding models" positioning (the Go title still says open, the catalog no longer does).
- Near-total catalog renewal: none of the 14 from May/2026 remains with the same ID on Dec/2026 Go except DeepSeek V4 Pro (K2.x→K3.x, GLM-5.x→5.3/5.4, MiMo-V2→V2.6, M2.x→M3/M4, Qwen3.5/3.6 Plus→3.7/3.8, DS V4 Flash→V4.1 Flash).
- Dec/2026 new vectors: contributor/free tiers trading data (Beam, Spark, Iceman), System One decision models, embeddings included, StepFun Step 5 and Tencent Hy4 as new families, and the promotional "Step 5 gets higher usage limits for a limited time" quota in the Console.

### Gaps
- Exact Dec/2025: Wayback CDX has no snapshots of `opencode.ai/docs/en/go/` or `opencode.ai/console/go` between Nov/2025–Feb/2026; the current endpoint only carries the model's release_date, not its Go-entry date. Do not assert a Dec/2025 list as fact.
- Launch dates for the Plus/Teams plans and for each model on Go (vs model release) unpublished in the consulted sources.
- Artificial Analysis does not publish Go prices (only API/provider prices); not used for Go quota/price.

## Zen vs Go — differences (synthesis for the remaining questions)

### Takeaway
Zen (Console, `opencode/`) = pay-as-you-go per token with no subscription, broad proprietary + open catalog; Go (`opencode-go/`) = subscription with a shared USD allowance, curated 37-ID catalog, 1.5×–20× subsidy over list, 5h/weekly/monthly limits, optional Extra Usage to exceed via the Zen balance.

### Cited Findings
- Zen: "You are charged per request and can add credits"; per-1M price table with context-size tiering (e.g. GPT-6 Luna ≤/>272K, Grok ≤/>200K, Haiku ≤/>100K) for most proprietary models — [Console models](https://opencode.ai/docs/console/models/)
- Zen includes models outside Go: GPT-6.2/6.1/6 Sol/Astra, GPT-5.x/Codex, Claude Opus/Sonnet/Fable, Gemini Neon/Carbon/Hydrogen and Flash 3.x, Grok 4.5/4.6/Build, paid Muse Ember/Wonder, Kimi K2.5/K2.6, Mistral Large, Amazon Ergo, images/video, more embeddings than Go — [Console models](https://opencode.ai/docs/console/models/)
- Partial overlap: GLM-5.3/Flash, Kimi K3/K3.1 Pro, Qwen3.8 Max/Flash, DeepSeek V4 Pro/V4.1 Flash, MiniMax M3, Grok 4.7, GPT-6/5.6 Luna, Haiku 5.5, Gemini Argon, Spark 1.2/1.3 (paid Zen without "Contributor" in the name, $1.25/$4.25 vs Go Contributor $0.10/$0.20 with training) — [Console models](https://opencode.ai/docs/console/models/); Go endpoint.
- Zen free rules: free-tier chat requires OpenCode; paid/Go work in other clients — [Console models](https://opencode.ai/docs/console/models/)
- Go clients require coding-agent traffic + own user-agent + `x-opencode-session` (except decision/embedding); validated: OpenCode, Claude Code, Codex, Hermes, Pi, etc. — [Go docs](https://opencode.ai/docs/console/go/)

### Inferences
- Choose Go when: repeated use of Go-catalog models and the $15–$200/month quota × price paid ($10/$40) beats Zen pay-as-you-go; choose Zen when: you need a model outside Go, per-token control, or Zen promos (e.g. GLM/DS 60% off) make the Zen list cheaper than a tight $15 Go quota.
- Spark Contributor on Go ≠ Spark on Zen: same base name, Go $0.10/$0.20 vs Zen $1.25/$4.25 (12.5×/21× cheaper) in exchange for training — not interchangeable without a privacy opt-in.

### Gaps
- Old Zen (pre-Console-rebrand) vs Dec/2025: current docs use "Console/OpenCode Models"; Dec/2025 Zen price history not collected (outside the requested Go-only scope).
