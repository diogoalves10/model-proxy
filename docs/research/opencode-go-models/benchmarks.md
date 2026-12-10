# Benchmarks for Planner vs Executor — OpenCode Go models (Dec/2026)

Confirmed Go scope: Kimi K3.1 Pro, GLM-5.4, MiniMax M4, Step 5, Qwen4 Max (+ Qwen3.8 Max/Flash-Next, Qwen3.7 Plus observed in sources), DeepSeek V4 Pro / V4.1 Flash 1017, Grok 4.7, Gemini 4 Argon (the only Gemini listed on Go in the consulted docs), GPT-6 Luna, Claude Haiku 5.5, MiMo-V2.6-Pro/Flash, Muse Spark 1.2/1.3 Contributor, Hy4/Flash, LongCat 2.5, GLM-5.3/5.3-Flash, MiniMax M3.1 Flash, Muse Ember 1.1 Free — [OpenCode Go docs](https://opencode.ai/docs/go/)

Source reference date: BenchLM verified 2026-12-09; AA leaderboard/current lists Dec/2026; Terminal-Bench 4.1 (tbench.ai). Names, versions and effort vary between sources — see the Limitations section.

## Q1 — AA Intelligence Index, Terminal-Bench, SWE-bench Verified/Pro, Aider Polyglot, BFCL, LiveCodeBench per Go model

### Takeaway
AA Index and Terminal-Bench 4.1 cover almost all Go models with independent values; SWE-bench Verified/Pro only exists lab-published for DeepSeek (and weaker predecessors from other families); Aider Polyglot has no Dec/2026 Go model; BFCL v4 also has no ranked Go models on BenchLM; LiveCodeBench only DeepSeek reports with a labelled metric. The planner/executor comparison must rest on AA + Terminal-Bench 4.1 + DeepSWE (the modern SWE-bench substitute in the sources) + proxies, not on all 6 requested metrics.

### Cited Findings
- AA Intelligence Index v5.0.2 (9 evals: AA-Briefcase, AutomationBench-AA, Terminal-Bench 4.1, FrontierCode-AA 2.0, AA-Omniscience, GDP.pdf, HLE-Diamond, CritPt v2 Hard, Terminal-Bench-Science 0.1) — Kimi K3.1 Pro 47, MiniMax M4 Max 47, Gemini 4 Argon High 51, Qwen4 Max 43, GLM-5.4 Max 42, Step 5 40, Claude Haiku 5.5 Max 37, Grok 4.7 Xhigh 35, DeepSeek V4.1 Flash 1017 Max 32, MiMo-V2.6-Pro 30, GPT-6 Luna Max 28, DeepSeek V4 Pro 0813 Max 23 — [Artificial Analysis leaderboard](https://artificialanalysis.ai/leaderboards/models)
- Terminal-Bench 4.1 resolution (±95% CI) and harness — Kimi K3.1 Pro (max, Claude Code) 59.7% ±4.2, Gemini 4 Argon (high, Antigravity) 55.5% ±2.8, Qwen4 Max (xhigh, mini-swe-agent) 45.2% ±3.5, GLM 5.4 (max, Claude Code) 44.2% ±3.4 (BenchLM) / 44.2 tbench table, Claude Haiku 5.5 (max, Claude Code) 40.0% ±3.6, Grok 4.7 (xhigh, Grok Build) 38.8% ±3.6, DeepSeek V4.1 Flash 1017 (max, Claude Code) 38.5% ±3.8, MiMo V2.6 Pro (none, mini-swe-agent) 27.0% ±3.6, GPT-6 Luna (max, Codex) 15.2% ±2.7, DeepSeek V4 Pro 0813 (max, Claude Code) 6.7% ±2.5 — [Terminal-Bench 4.1](https://www.tbench.ai/leaderboard); MiniMax M4 and Step 5 are not in the consulted public 4.1 table (M4 AA lists Terminal-Bench 4.1 56.1% on AA, contradicting its absence on tbench; Step 5 lab-reports 44.4% via BenchLM/AA) — [AA MiniMax M4](https://artificialanalysis.ai/models/minimax-m4); [BenchLM Step 5](https://benchlm.ai/models/step-5)
- SWE-bench Verified (500 tasks, display-only on BenchLM due to contamination/saturation; none of the 114 results with a documented independent run) — DeepSeek V4 Pro 80.6% (DeepSeek lab), GLM-5 77.8%, Qwen3.7 Max 80.4%, Kimi K2.6 80.2%, MiniMax M3 80.5%, Muse Spark 77.4%, Grok 4.20 76.7% (via Meta table), Kimi K2 65.8%, DeepSeek V3.1 66%, Gemini 2.5 Pro 63.8%; none of K3.1 Pro/GLM-5.4/M4/Step5/Qwen4 Max/DS Flash 1017/Grok 4.7/Gemini 4 Argon/Luna/Haiku 5.5/MiMo-V2.6 on the list — [BenchLM SWE-bench Verified](https://benchlm.ai/benchmarks/swe-bench-verified)
- SWE-bench Pro — only DeepSeek V4 Pro 55.4% (lab-reported) among Go models in the consulted sources; the rest have no row — [BenchLM DeepSeek V4 Pro](https://benchlm.ai/models/deepseek-v4-pro); BenchLM coding lists SWE-bench Pro as 4% of the coding reference weight, display with setup caution — [BenchLM Coding](https://benchlm.ai/coding)
- Modern SWE substitute — DeepSWE: DeepSeek V4.1 Flash 1017 77.0%, Gemini 4 Argon 77.9%, Qwen4 Max 75.7%, Kimi K3.1 Pro 75.5%, Step 5 74.8%, MiniMax M3.1 Flash 73.7%, MiMo-V2.6-Pro 71.9%, Grok 4.7 71.0%, GPT-6 Luna 66.6%, DeepSeek V4 Pro 62.7% (almost all lab-reported except AA/independent runs flagged on the pages) — [BenchLM Kimi](https://benchlm.ai/models/kimi-3-1-pro); [BenchLM DS Flash](https://benchlm.ai/models/deepseek-v4-1-flash); [BenchLM Gemini Argon](https://benchlm.ai/models/gemini-4-argon); [BenchLM Step 5](https://benchlm.ai/models/step-5); [BenchLM Qwen4 Max](https://benchlm.ai/models/qwen4-max); [BenchLM MiMo](https://benchlm.ai/models/mimo-v2-6-pro); [BenchLM Grok 4.7](https://benchlm.ai/models/grok-4-7); [BenchLM Luna](https://benchlm.ai/models/gpt-6-luna)
- Aider Polyglot (225 Exercism exercises) — the consulted public leaderboard ends with 2025 models (gpt-5 high 88.0%, Grok 4 high 79.6%, DeepSeek-V3.2-Exp 74.2%/70.2%, Qwen3 235B 59.6%, Kimi K2 59.1%); none of kimi-k3.1-pro/glm-5.4/minimax-m4/step-5/qwen4/deepseek-v4/grok-4.7/gemini-4/gpt-6-luna/haiku-5.5/mimo present — [Aider leaderboards](https://aider.chat/docs/leaderboards/)
- BFCL v4 (BenchLM, 26 models, 25 lab-reported) — leaders BTL-3 88.5%, Qwen3.7 Max 75.0%, Ling 3.0 Flash 73.0%, Qwen3.7 Plus 72.9%, Kimi K2.5 68.3% (via someone else's table); none of the requested Dec/2026 Go models appears — [BenchLM BFCL v4](https://benchlm.ai/benchmarks/bfcl-v4)
- LiveCodeBench — Pass@1-COT lane only DeepSeek: V4 Pro 93.5%, V4 Flash 0731 91.6% (both lab, display-only, DeepSeek report window); generic LiveCodeBench v6 enters the BenchLM coding basket (5%) but with no per-model table extracted here beyond DS V4 Pro via Vals 87.5% — [BenchLM LiveCodeBench Pass@1-COT](https://benchlm.ai/benchmarks/livecodebench-pass-1-cot); [BenchLM DS V4 Pro](https://benchlm.ai/models/deepseek-v4-pro)
- BenchLM Overall/Agentic/Coding (verified 2026-12-09, BenchAlign v6.0; Agentic 25% + Coding 25% + Reasoning 20% in Overall) — Overall: Step 5 72.5 (Estimated, 3 families), DeepSeek V4.1 Flash 70.7, Qwen4 Max 70.7, Kimi K3.1 Pro 70.1, GLM-5.4 63.3, Haiku 5.5 63.3, MiMo-V2.6-Pro 62.9, GPT-6 Luna 61.3, DeepSeek V4 Pro 61.0, Gemini 4 Argon 79.4 (non-Go ceiling context); Agentic weighted: Qwen4 Max 72.9, Step 5 72.5, Kimi 71.6, DS Flash 68.5, Haiku 5.5 68.3, MiMo-Pro 67.3, Luna 63.5, GLM-5.4 62.9, DS V4 Pro 59.9; Coding: DS Flash 78.7, Step 5 76.5, Kimi 74.7, Qwen4 Max 74.7, MiniMax M4 72.6, MiMo-Pro 66.9, Haiku 5.5 66.8, Luna 62.5, DS V4 Pro 57.5 — [BenchLM](https://benchlm.ai/); [BenchLM Agentic](https://benchlm.ai/agentic); [BenchLM Coding](https://benchlm.ai/coding)
- Official SWE-bench: Verified = 500 human-filtered instances; Bash Only = same mini-SWE-agent for all; Lite 300; Multilingual 300/42 repos/9 langs; scores are % Resolved of the model+agent setup, not of the model alone — [SWE-bench](https://www.swebench.com/)

### Inferences
- For Dec/2026 Go, comparable independent evidence concentrates in AA Index + Terminal-Bench 4.1 (AA or tbench) + BenchLM Agentic/Coding. SWE Verified/Pro, Aider, BFCL and LiveCodeBench are sparse and lab-reported and do not support a complete Go ranking — any table filling them all in is inventing or using predecessors.
- DeepSWE is the densest SWE proxy for Go in Dec/2026, but it is lab-reported for the most part — it weighs less than independent Terminal-Bench 4.1.

### Gaps
- Aider Polyglot: no public Dec/2026 runs for Go models — do not judge editing reliability via Aider; use Terminal-Bench/DeepSWE.
- BFCL: no v4 scores for Dec/2026 Go on BenchLM; BFCL v3 in the agentic basket (2%) with no per-Go-model table extracted.
- LiveCodeBench: only DeepSeek with a labelled metric; no common window/version for the rest.
- SWE-bench Verified/Pro: absent for most Go models; where it exists it is lab-reported with a non-normalised scaffold.
- MiniMax M4 / Step 5 in public Terminal-Bench 4.1 on tbench.ai: M4 appears on AA (56.1%) but not in the consulted tbench table; Step 5 lab/AA only — treat as independently unverified.

## Q2 — Who wins Planner vs Executor? Significant differences?

### Takeaway
Planner (long reasoning/decomposition): Gemini 4 Argon leads AA (51) but is expensive/slow and the only Gemini on Go; among pure open/Go models Kimi K3.1 Pro and MiniMax M4 tie on AA (47) with opposite cost/verbosity profiles. Executor (reliable multi-step tool calls, editing/testing): Kimi K3.1 Pro leads public Terminal-Bench 4.1 (59.7%); on cheap-executor cost/efficiency, DeepSeek V4.1 Flash 1017 dominates DeepSWE/BenchLM coding at $0.60/AA task.

### Cited Findings
- AA Index orders general/planner capability: Gemini 4 Argon 51 > Kimi 47 = MiniMax M4 47 > Qwen4 Max 43 > GLM-5.4 42 > Step 5 40 > Haiku 5.5 37 > Grok 4.7 35 > DS Flash 1017 32 > MiMo-Pro 30 > Luna 28 > DS V4 Pro 23 — [AA leaderboard](https://artificialanalysis.ai/leaderboards/models)
- Terminal-Bench 4.1 (independent terminal executor/agentic) orders differently: Kimi 59.7±4.2 > Gemini Argon 55.5±2.8 > Qwen4 Max 45.2±3.5 > GLM-5.4 44.2±3.4 > Haiku 5.5 40.0±3.6 > Grok 4.7 38.8±3.6 > DS Flash 38.5±3.8 > MiMo-Pro 27.0±3.6 > Luna 15.2±2.7 > DS V4 Pro 6.7±2.5; Step 5 44.4 lab; M4 AA 56.1 unconfirmed on tbench — [tbench.ai](https://www.tbench.ai/leaderboard)
- BenchLM Agentic (includes Terminal-Bench 4.1 4%, BFCL v4 2%, MCP Atlas, Toolathlon, τ-bench etc.): Qwen4 Max 72.9, Step 5 72.5, Kimi 71.6, DS Flash 68.5, Haiku 68.3, MiMo-Pro 67.3, Luna 63.5, GLM-5.4 62.9, DS V4 Pro 59.9 — [BenchLM Agentic](https://benchlm.ai/agentic)
- BenchLM Coding (includes DeepSWE 5%, SWE Pro 4%, LiveCodeBench v6 5%, Bug Hunt 5%): DS V4.1 Flash 78.7, Step 5 76.5, Kimi 74.7, Qwen4 Max 74.7, MiniMax M4 72.6, MiMo-Pro 66.9, Haiku 5.5 66.8, Luna 62.5, DS V4 Pro 57.5 — [BenchLM Coding](https://benchlm.ai/coding)
- Bug Hunt Bench (105 planted TS bugs, fix executor): DS V4.1 Flash 42.7 fixes (Max), Gemini Argon 40.7, Kimi 36.0, MiniMax M4 31.3, Grok 4.7 29.0, MiMo-Pro 22.7, Haiku 5.5 21.5, Luna 18.3; Qwen4/GLM-5.4/Step5 with no row on the pages — [BenchLM Kimi](https://benchlm.ai/models/kimi-3-1-pro); [BenchLM DS Flash](https://benchlm.ai/models/deepseek-v4-1-flash); [BenchLM Gemini Argon](https://benchlm.ai/models/gemini-4-argon); [BenchLM M4](https://benchlm.ai/models/minimax-m4); [BenchLM Grok](https://benchlm.ai/models/grok-4-7); [BenchLM MiMo](https://benchlm.ai/models/mimo-v2-6-pro); [BenchLM Haiku](https://benchlm.ai/models/claude-haiku-5-5); [BenchLM Luna](https://benchlm.ai/models/gpt-6-luna)
- Tool-calling proxy: DS V4 Pro Toolathlon 51.8 / Verified 74.1, MCP Atlas 73.6 (lab); MiMo-Pro Toolathlon-Verified 76.9 (lab); τ²-bench DS V4 Pro 96.2% via AA — no common Go harness — [BenchLM DS V4 Pro](https://benchlm.ai/models/deepseek-v4-pro); [BenchLM MiMo](https://benchlm.ai/models/mimo-v2-6-pro)
- Long-reasoning proxy (AA-LCR, CritPt): Kimi AA-LCR 86.3% / CritPt 24.6%; MiMo-Pro 86.3% / 26.6%; DS Flash 82.7% / 24.0%; Haiku 82.7% / 18.9%; Luna 83.3% / 19.4%; DS V4 Pro 80.3% / 18.0%; Grok 4.7 76.7% / 17.7%; GLM-5.4 MLCR-AA 20.6% (AA-LCR not listed); Step 5/M4/Qwen4 with no AA-LCR on the extracted BenchLM pages — [BenchLM Kimi](https://benchlm.ai/models/kimi-3-1-pro); [BenchLM MiMo](https://benchlm.ai/models/mimo-v2-6-pro); [BenchLM DS Flash](https://benchlm.ai/models/deepseek-v4-1-flash)

### Inferences
- Evidence-based planner recommendation: (1) Gemini 4 Argon if budget/latency allow — AA 51, but $7.06/task and 31.3 min; (2) Kimi K3.1 Pro — AA 47 + top public T-Bench on Go; (3) MiniMax M4 — AA 47 but 149k tokens/task and no confirmed public T-Bench, executor risk.
- Executor recommendation: (1) Kimi K3.1 Pro for maximum Go terminal quality; (2) DeepSeek V4.1 Flash 1017 for a cheap/fast volume executor (DeepSWE 77.0, Bug Hunt 42.7, BenchLM coding 78.7) despite T-Bench 4.1 of only 38.5 — the divergence signals patch strength, long-terminal weakness; (3) Qwen4 Max as a balanced executor/agentic (BenchLM Agentic 72.9, T-Bench 45.2) at AA cost $3.27.
- DS V4 Pro is a name trap: AA 23 and T-Bench 4.1 6.7% contradict lab SWE Verified 80.6% / LiveCodeBench 93.5% — scaffold/lab vs independent; do not use as a Go planner/executor without your own test. DS Flash 1017 inverts it: AA 32 > Pro 23.
- Significant differences: Go AA range 23–51 (2.2×); T-Bench 4.1 range 6.7–59.7% (9×) — executor separates more than planner. T-Bench CIs ±3–4pp: Kimi vs Gemini Argon within ~1–2 CI (59.7±4.2 vs 55.5±2.8 overlap), Qwen/GLM/Haiku/Grok/DS Flash form an indistinguishable 38–45% block.

### Gaps
- Without Go BFCL/Aider there is no clean isolated schema/tool-call reliability measure; Terminal-Bench mixes planning+execution+harness.
- The harness confounds: tbench uses Claude Code/Codex/Antigravity/Grok Build/mini-swe-agent per model — it is not just the model.
- Step 5/M4 independent T-Bench 4.1 still to confirm; executor rankings for those two are provisional.

## Q3 — Tokens/task and AA cost/task where available

### Takeaway
AA cost/task varies 47× across Go ($0.15 Luna to $7.77 Grok; Gemini Argon $7.06). AA output tokens/task vary 4.2× (Step 5 53.2k to Haiku 5.5 226k). AA cost/task is not Go cost (subscription with a shared allowance) — it only serves to compare verbosity×list price.

### Cited Findings
- AA per model (Index / USD cost per task / output tokens per task / time min per task / TTFT s): Gemini 4 Argon High 51 / $7.06 / 116k / 31.3 / 43.3; Kimi K3.1 Pro 47 / $3.68 / 72.2k / 35.4 / 151.3; MiniMax M4 Max 47 / $1.74 / 149k / 24.8 / 89.8; Qwen4 Max 43 / $3.27 / 105k / 18.9 / 65.1; GLM-5.4 Max 42 / $5.08 / 79.4k / 14.0 / 41.1; Step 5 40 / $1.48 / 53.2k / 7.4 / 25.5; Haiku 5.5 Max 37 / $0.41 / 226k / 14.6 / 170.3; Grok 4.7 Xhigh 35 / $7.77 / 105k / 18.3 / 43.1; DS V4.1 Flash Max 32 / $0.60 / 139k / 11.0 / 30.8; MiMo-V2.6-Pro 30 / $0.26 / 121k / 37.8 / 43.7; GPT-6 Luna Max 28 / $0.15 / 75.3k / 8.2 / 42.6; DS V4 Pro Max 23 / $1.77 / n/a-extracted / 17.0 / 56.4 — [AA leaderboard](https://artificialanalysis.ai/leaderboards/models); AA per-model pages cited above/below
- AA list price ($/1M in/out): Kimi 2.00/10.00; M4 0.80/3.10; GLM-5.4 1.40/4.40; Step5 1.00/2.70; Qwen4 1.50/4.50; DS Flash 0.30/1.20; MiMo-Pro 0.43/0.87; Luna 0.10/0.50; Haiku 0.10/0.50; Grok 2.00/6.00; Gemini Argon 4.00/20.00 — [AA Kimi](https://artificialanalysis.ai/models/kimi-k3-1-pro); [AA M4](https://artificialanalysis.ai/models/minimax-m4); [AA GLM](https://artificialanalysis.ai/models/glm-5-4); [AA Step](https://artificialanalysis.ai/models/step-5); [AA Qwen](https://artificialanalysis.ai/models/qwen4-max); [AA DS Flash](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017)
- Extreme verbosity: Haiku 226k output/task (worst on Go) despite $0.41/task at a 0.10/0.50 price; M4 149k and DS Flash 139k also very verbose; Step 5 53.2k is the most concise; Kimi 72.2k concise for its level (class median 78.1k) — [AA Haiku](https://artificialanalysis.ai/models/claude-haiku-5-5); [AA Step](https://artificialanalysis.ai/models/step-5); [AA Kimi](https://artificialanalysis.ai/models/kimi-k3-1-pro)
- Terminal-Bench 4.1 tokens/cost of the full run (not per AA task): Kimi 3.2B tokens/$1.1k, Haiku 12.1B/$1.0k, Grok 4.7 5.5B/$3.7k, DS Flash 8.2B/$0.2k, MiMo-Pro 7.8B/$0.3k, Luna 3.9B/$0.1k, DS V4 Pro 3.8B/$0.7k, GLM-5.4 4.0B/$1.5k, Qwen4 11.6B/$1.3k, Gemini Argon 2.8B/$1.1k — [tbench.ai](https://www.tbench.ai/leaderboard)
- Go is a subscription ($10/month Go, $40 Plus, $20/member Teams) with a shared monthly allowance per model and 5h=20%/weekly=50% limits; Go token price ≠ AA list price — [OpenCode Go docs](https://opencode.ai/docs/go/)

### Inferences
- AA cost-effectiveness (Index per $): MiMo-Pro 30/$0.26, DS Flash 32/$0.60 and Luna 28/$0.15 lead on cheap; Gemini Argon/Grok/Kimi/GLM are 10–50× more expensive per task.
- Volume executor on Go: DS Flash and MiMo-Pro on price, but MiMo-Pro is slow (37.8 min/AA task, 53 tok/s) — real executor throughput may be worse than DS Flash (211 tok/s).
- Haiku 5.5 cheap per token but burns allowance via 226k tokens/task — on Go it can exhaust quota faster than Step 5/Kimi.

### Gaps
- AA tokens/task for DS V4 Pro not extracted from the model pages (the leaderboard gives cost/time, not tokens read here).
- Real Go cost per task depends on the per-model Go allowance/price (console), not collected — AA $ is list price, not the Go bill.
- AA input tokens/task only partial on the pages (Kimi 10.9M, M4 22.2M, GLM 17M, Step 10.4M, Qwen 16M, DS Flash 30.6M, Haiku 23.8M, Luna 9.16M, Grok 10.4M, Gemini 11.2M, MiMo 12.1M).

## Q4 — Limitations: missing data, diverging versions

### Takeaway
The biggest limitation is the total absence of comparable Aider/BFCL/LiveCodeBench for Dec/2026 Go and lab-reported SWE with different scaffolds; the second is version divergence (Terminal-Bench 2.0/2.1/4.0/4.1, AA Index v5.0.2 vs loaded BenchLM numbers) that can invert rankings if mixed.

### Cited Findings
- BenchLM states: SWE-bench Verified display-only since BenchAlign v5.6 due to contamination/saturation; 0/114 Verified results with a documented independent run (108 lab) — [BenchLM SWE Verified](https://benchlm.ai/benchmarks/swe-bench-verified)
- BenchLM BFCL v4: 0/26 with an independent run (25 lab) — [BenchLM BFCL v4](https://benchlm.ai/benchmarks/bfcl-v4)
- Terminal-Bench versions not comparable: DS V4 Pro 67.9% (2.0 lab), 87.9% (2.1 lab) / 54.7% (2.1 Vals), 6.7% (4.1 tbench); MiMo-Pro 89.9% (2.1 lab) vs 27.0% (4.1); DS Flash 90.6% (2.1 lab) vs 38.5% (4.1); Kimi 65.7% (4.0 lab) vs 59.7% (4.1) vs AA 68.2% (4.1 AA) — [BenchLM DS Pro](https://benchlm.ai/models/deepseek-v4-pro); [BenchLM MiMo](https://benchlm.ai/models/mimo-v2-6-pro); [BenchLM DS Flash](https://benchlm.ai/models/deepseek-v4-1-flash); [BenchLM Kimi](https://benchlm.ai/models/kimi-3-1-pro)
- AA Index v5.0.2 mixes 9 evals and changes with versions (new Terminal-Bench 4.1, FrontierCode-AA 2.0); BenchLM Overall is BenchAlign v6.0 with Agentic 25/Coding 25/Reasoning 20/Knowledge 15/Math 10/IF 5 weights — do not add AA+BenchLM as the same scale — [AA Kimi](https://artificialanalysis.ai/models/kimi-k3-1-pro); [BenchLM](https://benchlm.ai/)
- Effort changes everything: AA by effort — Luna Max 28 vs Low 10; Haiku Max 37 vs Low 19; GLM Max 42 vs Low 31; DS Flash Max 32 vs Non-reasoning 19; M4 Max 47 vs Low 40 — [AA Luna](https://artificialanalysis.ai/models/gpt-6-luna); [AA Haiku](https://artificialanalysis.ai/models/claude-haiku-5-5); [AA GLM](https://artificialanalysis.ai/models/glm-5-4); [AA DS Flash](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017); [AA M4](https://artificialanalysis.ai/models/minimax-m4)
- Uneven BenchLM coverage (conservative Overall with partial coverage): Kimi 92/860, DS Flash 78, Haiku 65, DS Pro 67, Qwen4 33, MiMo 38, GLM-5.4 18, Step 5 16, M4 16 with no computed Overall — [BenchLM Kimi](https://benchlm.ai/models/kimi-3-1-pro); [BenchLM M4](https://benchlm.ai/models/minimax-m4); [BenchLM GLM](https://benchlm.ai/models/glm-5-4); [BenchLM Step](https://benchlm.ai/models/step-5)
- Step 5's BenchLM Overall is Estimated (3 source families, weight 0.72) vs Supported for the rest — rank #19 the most uncertain — [BenchLM](https://benchlm.ai/)
- Aider stalled: last top run Aug/Oct 2025; no current Go models — [Aider](https://aider.chat/docs/leaderboards/)

### Inferences
- Do not mix lab Terminal-Bench 2.x with independent 4.1: DS Pro/MiMo/DS Flash look excellent on 2.1 lab and weak on 4.1 — likely a difficulty/harness difference, not just regression.
- Lab SWE Verified 80%+ for predecessors (Kimi K2.6, Qwen3.7, GLM-5) does not extrapolate to Dec/2026 K3.1/GLM-5.4/Qwen4.
- A robust decision requires your own Go test (real allowance, Go-endpoint vs AA-list latency) — external benchmarks use the labs' endpoints/harnesses.

### Gaps
- No primary source located for official Dec/2026 BFCL per Go model beyond BenchLM; no updated Aider.
- No independent SWE-bench Pro/Verified runs (SWE-bench team / mini-SWE-agent Bash Only) extracted per Go model — the official leaderboard is JS/compare, not a table scrapeable here.
- LiveCodeBench: no single Dec/2026 version/window for all.
- Per-model Go monthly price/limit (console) not collected — needed for real per-task Go cost.
