# Cheapest sufficient model for super-simple tasks — OpenCode Go (Dec/2026)

## Go flash/luna/mini candidates: prices, context, Go limits

### Takeaway
Hy4 Flash has the lowest per-1M price on Go; Muse Spark Contributor has the lowest per-trivial-task cost among those named if you accept training/limited regions. Step 5 is not a cheap flash — it is a $1.00/$2.70 flagship. GPT-6 Luna is neither the cheapest per 1M nor per task.

### Cited Findings
- GPT-6 Luna (Go): $0.10 in / $0.50 out per 1M, cache read $0.01, 1.05M context (922K input, 128K output), Go monthly_usage $15, reasoning effort none–max, structured_output true — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- DeepSeek V4.1 Flash 1017 (Go): $0.15 in / $0.60 out (AA lists $0.30/$1.20; Go applies a ~50% discount), cache read $0.003, 1M context/384K output, Go monthly $100, reasoning low/high/max — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models); AA confirms the $0.30/$1.20 list — [Artificial Analysis DeepSeek V4.1 Flash 1017](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017)
- MiniMax M3.1 Flash (Go): $0.15/$0.60, cache $0.015, 1M context/524K output, Go monthly $20, reasoning low–max — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- MiMo-V2.6-Flash (Go): $0.14/$0.28, cache $0.0028, ~1.05M context/131K output, Go monthly $60 — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Step 5 (Go): $1.00/$2.70, cache $0.10, 1M context/65K output, Go monthly $60 (limited/promotional) — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models); AA confirms $1.00/$2.70 — [Artificial Analysis Step 5](https://artificialanalysis.ai/models/step-5)
- Hy4 Flash (Go, "other flash"): $0.07/$0.281, cache $0.003, ~1.05M context/65K output, Go monthly $100, reasoning none/high — lowest absolute price among paid Go chat models — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- GLM-5.3-Flash (Go): $0.15/$0.50, cache $0.03, 1M context/131K output, Go monthly $60 — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Qwen3.8 Flash (Go): $0.15/$0.47, cache read $0.016/write $0.20, 1M context/131K output, Go monthly $30 — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Claude Haiku 5.5 (mini/Haiku): $0.10/$0.50 (rises to $0.50/$2.50 >100K ctx), 1M context/128K output, Go monthly $15 — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Muse Spark 1.2/1.3 Contributor (Go): $0.10/$0.20, cache $0.002, 1.05M context/131K output, Go monthly $60, `training:true`, limited regions — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- GPT-5.6 Luna (Go, predecessor): $0.20/$1.20, 1.05M context, Go monthly $15 — dominated by GPT-6 Luna on price — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Go plan: $10/month, shared 5h/weekly/monthly limits; each model has a monthly limit in $ (e.g. Luna $15 vs Hy4 Flash $100) — using only one model exhausts a different fraction of the allowance — [OpenCode Go docs](https://opencode.ai/docs/go/); per-model requests/5h estimates in the console — [OpenCode Go console](https://opencode.ai/console/go)
- All candidates have ≥1M context: context does not differentiate for short tasks; long-input price and quota limits do — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)

### Inferences
- Ordering by $/1M output only: Hy4 Flash ($0.281) < MiMo Flash ($0.28≈tie) < Spark Contributor ($0.20, but training) < GPT-6 Luna/Haiku/GLM Flash ($0.50) < DeepSeek Go/MiniMax ($0.60) << Step 5 ($2.70).
- Blended input+output order for short prompts (500 in/100 out and 2000 in/300 out) in the next section. Step 5 is 8–12× more expensive than Luna/MiMo even with its promotional $60 quota: a bigger quota ≠ a lower per-task cost.
- DeepSeek V4.1 Flash on Go is half the AA list price; comparing against the direct AA price overstates Go cost 2×. DeepSeek's weekday 2× peak multiplier (see endpoint) can wipe out the discount during 01–04/06–10 UTC hours — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)

### Gaps
- The dedicated AA pages for Hy4 Flash and Qwen3.8 Flash returned 404 in Dec/2026; no verifiable AA TTFT/speed/verbosity for those two. Do not invent.
- Go prices change; the endpoint is the primary source in Dec/2026, the console may diverge from the AA list.

## Which is really cheapest overall for short output? Does verbosity penalise?

### Takeaway
With tight `max_tokens` and minimum/none effort, Hy4 Flash (~$0.000063/title, $0.000224/summary) and Spark Contributor (~$0.000070/$0.000260) win. Without reasoning control, verbosity/reasoning tokens dominate: AA cost per II task inverts the ranking (MiMo $0.13 and Ember $0.077 vs MiniMax $0.49, DeepSeek $0.60).

### Cited Findings
- Computed illustrative cost (500 tok in + 100 out): Hy4 Flash $0.000063, Spark $0.000070, MiMo $0.000098, GPT-6 Luna/Haiku $0.000100, Qwen Flash $0.000122, GLM Flash $0.000125, DeepSeek Go/MiniMax $0.000135, Step 5 $0.000770 — derived from the Go prices above [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Illustrative cost (2000 in + 300 out): Hy4 Flash $0.000224, Spark $0.000260, MiMo $0.000364, Luna/Haiku $0.000350, Qwen $0.000441, GLM $0.000450, DeepSeek/MiniMax $0.000480, Step 5 $0.002810 — derived from the Go prices above [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- AA cost per Intelligence Index task (long/agentic tasks, includes reasoning): MiMo-V2.6-Flash $0.13, GPT-6 Luna ~$0.15 (max), MiniMax M3.1 Flash $0.49, GLM-5.3-Flash $0.58, DeepSeek V4.1 Flash 1017 $0.60, Haiku 5.5 $0.41, Step 5 $1.48 — [AA MiMo](https://artificialanalysis.ai/models/mimo-v2-6-flash); [AA GPT-6 Luna](https://artificialanalysis.ai/models/gpt-6-luna); [AA MiniMax M3.1 Flash](https://artificialanalysis.ai/models/minimax-m3-1-flash); [AA GLM-5.3 Flash](https://artificialanalysis.ai/models/glm-5-3-flash); [AA DeepSeek 1017](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017); [AA Step 5](https://artificialanalysis.ai/models/step-5)
- AA verbosity (output tok/II task): Step 5 53.2K (concise), GPT-6 Luna max 75.3K / low 3.3K / non-reasoning 10.1K, MiMo 132K, GLM Flash 134K, MiniMax 138K, DeepSeek 1017 max 139K / high 110K / non-reasoning 65.4K, Haiku max 226K — proves effort controls tokens 10–20× — [AA GPT-6 Luna](https://artificialanalysis.ai/models/gpt-6-luna); [AA DeepSeek 1017](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017); [AA MiMo](https://artificialanalysis.ai/models/mimo-v2-6-flash); [AA MiniMax](https://artificialanalysis.ai/models/minimax-m3-1-flash); [AA Step 5](https://artificialanalysis.ai/models/step-5)
- AA defines II cost/task as the weighted input+cache+reasoning+answer sum — reasoning tokens count at the output price, so a model that is "cheap per 1M" but verbose in reasoning turns expensive — [AA GPT-6 Luna](https://artificialanalysis.ai/models/gpt-6-luna); methodology summarised in [AA models](https://artificialanalysis.ai/models)
- Go quota inverts the pay-as-you-go reading: Hy4 Flash/DeepSeek have $100/month on Go vs Luna/Haiku $15/month, MiniMax Flash only $20/month — the same task consumes a much smaller fraction of the allowance on Hy4 Flash/DeepSeek — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models); [OpenCode Go console](https://opencode.ai/console/go)

### Inferences
- For forced short output (title/commit/extraction, ≤150 tok, effort none/low/minimal, `max_tokens`): ranking = price/1M. Practical permanent winner: Hy4 Flash; if rejecting a model without AA speed, MiMo-V2.6-Flash ($0.28 out) or GPT-6 Luna low/none ($0.10/$0.50) are the next verifiable ones.
- For summary/FAQ without a reasoning limit: verbosity penalty 2–4× (MiniMax/DeepSeek/GLM generate ~135K II tok vs Step 53K, Luna low 3.3K). Required mitigation: effort=none/low, prompt "reply only X", `max_tokens`. Without that, "cheapest per 1M" is irrelevant.
- AA cost per task is not cost per trivial task: II uses long multi-step tasks; extrapolating $0.13–$1.48 to a short title overstates 1000×. Use the formula above with Go prices.
- Spark Contributor only wins if you accept `training:true` + limited region; otherwise Hy4 Flash is the clean winner on price and quota.

### Gaps
- No AA measurement of reasoning tokens on short trivial tasks; the gap between II (max) and real low/none use is unquantified by any primary source.
- Hy4 Flash: no AA speed/verbosity data; unknown risk of hidden reasoning even at effort none/high (it only has none/high, no low).

## Latency: tokens/s and time-to-first-token

### Takeaway
At minimum effort, GPT-6 Luna low/non-reasoning and DeepSeek non-reasoning are fastest on TTFT (~0.9–1.9s). At max/default effort, all explode to 25–170s TTFT — trivial latency requires low effort, not a "flash" in the name.

### Cited Findings
- GPT-6 Luna AA: 153 tok/s output (max), 122 tok/s (low), 117 tok/s (non-reasoning); answer TTFT 42.61s (max), 1.85s (low), 1.46s (non-reasoning); II time/task 0.4 min (low) vs 8.2 min (max) — [AA GPT-6 Luna](https://artificialanalysis.ai/models/gpt-6-luna)
- DeepSeek V4.1 Flash 1017 AA: 211 tok/s (max), 223 (high), 209 (non-reasoning); TTFT 30.79s (max), 14.90s (high), 0.87s (non-reasoning) — [AA DeepSeek 1017](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017)
- MiniMax-M3.1-Flash AA (max only published): 129 tok/s, TTFT 44.84s, 17.9 min/II task — [AA MiniMax M3.1 Flash](https://artificialanalysis.ai/models/minimax-m3-1-flash)
- MiMo-V2.6-Flash AA: 36 tok/s, TTFT 37.89s, 60.4 min/II task (slowest of the set), despite "Flash" — [AA MiMo](https://artificialanalysis.ai/models/mimo-v2-6-flash)
- GLM-5.3-Flash AA (max): 59 tok/s, TTFT 80.97s, 37.9 min/II task — [AA GLM-5.3 Flash](https://artificialanalysis.ai/models/glm-5-3-flash)
- Step 5 AA: 119 tok/s, TTFT 25.46s, 7.4 min/II task — [AA Step 5](https://artificialanalysis.ai/models/step-5)
- Haiku 5.5 AA: 257 tok/s (max) but TTFT 170.31s (max), 5.75s (low); time/task 2.2 min (low) vs 14.6 min (max) — [AA Haiku 5.5](https://artificialanalysis.ai/models/claude-haiku-5-5)
- Available reasoning effort: Luna none–max, DeepSeek low/high/max, MiniMax low–max, MiMo reasoning with no listed effort, GLM low/high/max, Hy4 only none/high — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)

### Inferences
- The "Flash" name ≠ low AA latency: MiMo Flash is the slowest in tok/s; GLM Flash TTFT 81s at max. For trivial, choose by TTFT at minimum effort, not by name.
- Practical trivial order (effort none/low): DeepSeek non-reasoning (0.87s TTFT, 209 tok/s) ≈ Luna non-reasoning/low (1.46–1.85s, 117–122 tok/s) << the rest at max/default. MiMo/MiniMax/GLM only competitive if low effort forces a short TTFT — unproven in AA (MiMo has no granular effort on the Go endpoint).
- Short output (100 tok) at 120–220 tok/s = 0.5–0.8s generation; reasoning TTFT dominates total latency. So `effort=none/low` matters more than the tok/s difference.

### Gaps
- No AA TTFT for Hy4 Flash, Qwen3.8 Flash, Spark Contributor in Dec/2026 (pages 404 or unmeasured).
- AA speed is by own/median provider, not necessarily the OpenCode Go endpoint; it may diverge.

## When trivial fails vs fast — sufficiency

### Takeaway
For the 6 listed tasks, no candidate "fails on intelligence" if effort and format are controlled; the real failures are verbosity, format/tool-call and hallucination in FAQ. The flash models' Intelligence Index 27–32 already far exceeds what is needed.

### Cited Findings
- AA Intelligence Index: DeepSeek 1017 max 32/high 29/non-reasoning 19, MiniMax M3.1 Flash 29, GLM Flash 28, MiMo Flash 27, GPT-6 Luna max 28/medium 18/low 10/non-reasoning 9, Haiku 5.5 max 37/low 19, Step 5 40 — [AA DeepSeek 1017](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017); [AA GPT-6 Luna](https://artificialanalysis.ai/models/gpt-6-luna); [AA MiMo](https://artificialanalysis.ai/models/mimo-v2-6-flash); [AA MiniMax](https://artificialanalysis.ai/models/minimax-m3-1-flash)
- Terminal-Bench 4.1 (agentic coding, demand proxy): Luna max 12.6%, DeepSeek 1017 max 32.3%, MiMo 23.7%, MiniMax 25.8% — even a "weak" low/non-reasoning model keeps base capability for short text, but unmeasured on trivial — [AA GPT-6 Luna](https://artificialanalysis.ai/models/gpt-6-luna); [AA DeepSeek 1017](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017); [AA MiMo](https://artificialanalysis.ai/models/mimo-v2-6-flash)
- AA-Omniscience non-hallucination: MiMo 47.8%, DeepSeek 1017 35.9%, Luna max 20.7%, MiniMax 6.3% — the main FAQ/summary risk is inventing, not reasoning — [AA MiMo](https://artificialanalysis.ai/models/mimo-v2-6-flash); [AA MiniMax](https://artificialanalysis.ai/models/minimax-m3-1-flash); [AA GPT-6 Luna](https://artificialanalysis.ai/models/gpt-6-luna)
- Structured output: Luna, DeepSeek, MiMo, GLM Flash, Hy4 Flash, Qwen Flash have `structured_output:true`; MiniMax M3.1 Flash and Step 5 do not list it — relevant for classifying/extracting a file name — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Capabilities: Luna and Haiku have strict/search tools; DeepSeek/MiMo/GLM have tools; MiniMax only auto tools — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)

### Inferences
- Titles/commit messages/name extraction: any flash/luna at none/low effort suffices; typical failure = returning a long explanation or extra markdown. Fix with imperative prompt + `max_tokens` + structured output, not a bigger model.
- Classification: biggest risk = label outside the set. Require enum/structured output; Luna/MiMo/DeepSeek/Hy4 preferable to MiniMax/Step5 on that field.
- Summaries: sufficiency depends on not hallucinating facts; low non-hallucination models (MiniMax 6.3%) require grounding in the supplied text and quoting.
- Code FAQ: the only task where intelligence counts a little (needs API knowledge). DeepSeek 1017 non-reasoning II 19 and Luna low II 10 may fail subtle questions; keep low/medium effort here, none only for trivial FAQ lookups in the code/context itself.
- Fast (Step 5/Haiku) only "necessary" when: multi-step tool/agentic work, chained reasoning, or high factual precision. For the 6 tasks with short context and non-critical tool calls, paying 5–10× for Step 5 buys no proportional quality.

### Gaps
- No public benchmark specific to titles/commits/extraction/trivial-FAQ for these models; inference from II + Terminal-Bench + hallucination is a proxy, not a direct measurement.
- No per-model format-error rate (invalid JSON, invalid label) on short tasks.

## Muse Ember free until 2026-12-15 vs permanent Go focus

### Takeaway
Ember 1.1 Free on Go is $0 during a limited-time promotion, with a separate quota — it always wins while it lasts. AA lists the Meta price $0.07/$0.35 and II 41, but the Go endpoint shows $0/free; do not plan a permanent tier on it.

### Cited Findings
- Muse Ember 1.1 Free (Go): $0 in/out, ~1.05M context/270K output, reasoning minimal–max, structured_output true, `training:false`, limited regions, monthly_usage null (free), description "free for a limited time", release 2026-12-09 — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Go docs: Muse Ember 1.1 Free "Free for a limited time", 30-day retention, no training, availability subject to Meta's Geographic Use Policy — [OpenCode Go docs](https://opencode.ai/docs/go/)
- AA Muse Ember 1.1 (Max, Meta list): II 41, $0.07/$0.35, blended $0.0504, 312 tok/s, TTFT 10.83s, 5.1 min/II task, $0.0773/II task, 95.9K output tok/II task, 1M context, Terminal-Bench 4.1 54.0% — [AA Muse Ember 1.1](https://artificialanalysis.ai/models/muse-ember-1-1)
- The request cites free until 2026-12-15 (unconfirmed in the sources above beyond "limited time"); the Go endpoint publishes no end date — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)

### Inferences
- While free: use Ember 1.1 Free for trivial ($0 cost, consumes no paid Go allowance, II 41 >> flash). After 2026-12-15/the promo ends: permanent fallback = Hy4 Flash (price) or MiMo/Luna (verified AA speed).
- If the promo ends and the price returns to the AA list $0.07/$0.35, Ember would be comparable in $/trivial-task to Hy4 Flash ($0.000070 vs $0.000063 at 500/100) with much higher intelligence — but that is speculation until Go publishes a paid price; do not assume it.
- Free Ember does not solve permanence: quota/features can change without notice; design with automatic fallback to Hy4 Flash/Luna is mandatory.

### Gaps
- The exact end date (2026-12-15) is unconfirmed in any consulted Go/AA primary source; treat it as the request's deadline, not a verified fact.
- Post-promotion Go price unknown; the AA Meta list ≠ future Go price.
- Ember TTFT at minimum effort unpublished by AA (max only 10.83s); at max it is already faster than flash max, but trivial should use minimal/low.

## Operational recommendation (synthesis for the writer)

### Takeaway
Permanent pattern: Hy4 Flash as the cheap default; GPT-6 Luna none/low as the AA-verified alternative; DeepSeek non-reasoning when TTFT latency rules. Ember Free only as a temporary bonus.

### Cited Findings
- Hy4 Flash lowest Go $/1M ($0.07/$0.281) and largest usable quota ($100/month) among cheap paid models — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Luna low/non-reasoning TTFT 1.46–1.85s and 3.3–10.1K II tok vs max 42.6s/75.3K — effort is the lever — [AA GPT-6 Luna](https://artificialanalysis.ai/models/gpt-6-luna)
- DeepSeek non-reasoning TTFT 0.87s, II 19 — sufficient for trivial and smarter than Luna low — [AA DeepSeek 1017](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017)

### Inferences
- Trivial default (title, commit, name extraction, enum classification): Hy4 Flash effort none, `max_tokens` 30–150, structured output where available. Fallback if format fails: GPT-6 Luna none/low or MiMo-V2.6-Flash.
- Summary/FAQ with short context: Hy4 Flash none/low short; if the answer looks hallucinated or shallow, raise to DeepSeek high or Luna medium on that call only — do not change the global default.
- Critical interactive latency (UI): DeepSeek V4.1 Flash non-reasoning or Luna non-reasoning; avoid MiMo Flash (36 tok/s AA) and GLM Flash max (81s TTFT) without proven low effort.
- Never Step 5 for trivial: $1.00/$2.70 = 8–12× cost, unnecessary II 40, no listed structured_output.
- Ember 1.1 Free: use until the promo ends; implement an automatic switch to Hy4 Flash/Luna on 2026-12-15.

### Gaps
- Hy4 Flash with no AA speed/TTFT/verbosity: validate empirically over 20–50 trivial calls (p50/p95 latency, reasoning tokens, format rate) before making it the sole default.
- DeepSeek's weekday 2× peak multiplier can raise costs in specific UTC windows; Hy4/Luna with no listed multiplier are more predictable.
