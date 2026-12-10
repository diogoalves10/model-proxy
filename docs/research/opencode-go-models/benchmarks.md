# Benchmarks para Planner vs Executor — Modelos OpenCode Go (dez/2026)

Escopo Go confirmado: Kimi K3.1 Pro, GLM-5.4, MiniMax M4, Step 5, Qwen4 Max (+ Qwen3.8 Max/Flash-Next, Qwen3.7 Plus observados nas fontes), DeepSeek V4 Pro / V4.1 Flash 1017, Grok 4.7, Gemini 4 Argon (único Gemini listado em Go na doc consultada), GPT-6 Luna, Claude Haiku 5.5, MiMo-V2.6-Pro/Flash, Muse Spark 1.2/1.3 Contributor, Hy4/Flash, LongCat 2.5, GLM-5.3/5.3-Flash, MiniMax M3.1 Flash, Muse Ember 1.1 Free — [OpenCode Go docs](https://opencode.ai/docs/go/)

Data de referência das fontes: BenchLM verificado 2026-12-09; AA leaderboard/listas correntes dez/2026; Terminal-Bench 4.1 (tbench.ai). Nomes, versões e effort variam entre fontes — ver secção Limitações.

## Q1 — AA Intelligence Index, Terminal-Bench, SWE-bench Verified/Pro, Aider Polyglot, BFCL, LiveCodeBench por modelo Go

### Takeaway
AA Index e Terminal-Bench 4.1 cobrem quase todos os modelos Go com valores independentes; SWE-bench Verified/Pro só existe publicado por lab para DeepSeek (e antecessores mais fracos de outras famílias); Aider Polyglot não tem nenhum modelo Go dez/2026; BFCL v4 também não tem modelos Go ranqueados na BenchLM; LiveCodeBench só DeepSeek reporta com métrica rotulada. A comparação planner/executor tem de assentar em AA + Terminal-Bench 4.1 + DeepSWE (a substituta moderna de SWE-bench nas fontes) + proxies, não nas 6 métricas pedidas todas.

### Cited Findings
- AA Intelligence Index v5.0.2 (9 evals: AA-Briefcase, AutomationBench-AA, Terminal-Bench 4.1, FrontierCode-AA 2.0, AA-Omniscience, GDP.pdf, HLE-Diamond, CritPt v2 Hard, Terminal-Bench-Science 0.1) — Kimi K3.1 Pro 47, MiniMax M4 Max 47, Gemini 4 Argon High 51, Qwen4 Max 43, GLM-5.4 Max 42, Step 5 40, Claude Haiku 5.5 Max 37, Grok 4.7 Xhigh 35, DeepSeek V4.1 Flash 1017 Max 32, MiMo-V2.6-Pro 30, GPT-6 Luna Max 28, DeepSeek V4 Pro 0813 Max 23 — [Artificial Analysis leaderboard](https://artificialanalysis.ai/leaderboards/models)
- Terminal-Bench 4.1 resolução (±95% CI) e harness — Kimi K3.1 Pro (max, Claude Code) 59.7% ±4.2, Gemini 4 Argon (high, Antigravity) 55.5% ±2.8, Qwen4 Max (xhigh, mini-swe-agent) 45.2% ±3.5, GLM 5.4 (max, Claude Code) 44.2% ±3.4 (BenchLM) / 44.2 tabela tbench, Claude Haiku 5.5 (max, Claude Code) 40.0% ±3.6, Grok 4.7 (xhigh, Grok Build) 38.8% ±3.6, DeepSeek V4.1 Flash 1017 (max, Claude Code) 38.5% ±3.8, MiMo V2.6 Pro (none, mini-swe-agent) 27.0% ±3.6, GPT-6 Luna (max, Codex) 15.2% ±2.7, DeepSeek V4 Pro 0813 (max, Claude Code) 6.7% ±2.5 — [Terminal-Bench 4.1](https://www.tbench.ai/leaderboard); MiniMax M4 e Step 5 não estão na tabela pública 4.1 consultada (M4 AA lista Terminal-Bench 4.1 56.1% no AA, contradiz ausência na tbench; Step 5 lab-reporta 44.4% via BenchLM/AA) — [AA MiniMax M4](https://artificialanalysis.ai/models/minimax-m4); [BenchLM Step 5](https://benchlm.ai/models/step-5)
- SWE-bench Verified (500 tarefas, display-only na BenchLM por contaminação/saturação; nenhum dos 114 resultados com run independente documentado) — DeepSeek V4 Pro 80.6% (lab DeepSeek), GLM-5 77.8%, Qwen3.7 Max 80.4%, Kimi K2.6 80.2%, MiniMax M3 80.5%, Muse Spark 77.4%, Grok 4.20 76.7% (via tabela Meta), Kimi K2 65.8%, DeepSeek V3.1 66%, Gemini 2.5 Pro 63.8%; nenhum K3.1 Pro/GLM-5.4/M4/Step5/Qwen4 Max/DS Flash 1017/Grok 4.7/Gemini 4 Argon/Luna/Haiku 5.5/MiMo-V2.6 na lista — [BenchLM SWE-bench Verified](https://benchlm.ai/benchmarks/swe-bench-verified)
- SWE-bench Pro — só DeepSeek V4 Pro 55.4% (lab-reportado) entre modelos Go nas fontes consultadas; resto sem linha — [BenchLM DeepSeek V4 Pro](https://benchlm.ai/models/deepseek-v4-pro); BenchLM coding lista SWE-bench Pro como 4% do peso de referência coding, display com cautela de setup — [BenchLM Coding](https://benchlm.ai/coding)
- Substituto SWE moderno — DeepSWE: DeepSeek V4.1 Flash 1017 77.0%, Gemini 4 Argon 77.9%, Qwen4 Max 75.7%, Kimi K3.1 Pro 75.5%, Step 5 74.8%, MiniMax M3.1 Flash 73.7%, MiMo-V2.6-Pro 71.9%, Grok 4.7 71.0%, GPT-6 Luna 66.6%, DeepSeek V4 Pro 62.7% (quase todos lab-reportados exceto AA/runs independentes assinalados nas páginas) — [BenchLM Kimi](https://benchlm.ai/models/kimi-3-1-pro); [BenchLM DS Flash](https://benchlm.ai/models/deepseek-v4-1-flash); [BenchLM Gemini Argon](https://benchlm.ai/models/gemini-4-argon); [BenchLM Step 5](https://benchlm.ai/models/step-5); [BenchLM Qwen4 Max](https://benchlm.ai/models/qwen4-max); [BenchLM MiMo](https://benchlm.ai/models/mimo-v2-6-pro); [BenchLM Grok 4.7](https://benchlm.ai/models/grok-4-7); [BenchLM Luna](https://benchlm.ai/models/gpt-6-luna)
- Aider Polyglot (225 exercícios Exercism) — leaderboard público consultado termina em modelos 2025 (gpt-5 high 88.0%, Grok 4 high 79.6%, DeepSeek-V3.2-Exp 74.2%/70.2%, Qwen3 235B 59.6%, Kimi K2 59.1%); nenhum kimi-k3.1-pro/glm-5.4/minimax-m4/step-5/qwen4/deepseek-v4/grok-4.7/gemini-4/gpt-6-luna/haiku-5.5/mimo presente — [Aider leaderboards](https://aider.chat/docs/leaderboards/)
- BFCL v4 (BenchLM, 26 modelos, 25 lab-reportados) — líderes BTL-3 88.5%, Qwen3.7 Max 75.0%, Ling 3.0 Flash 73.0%, Qwen3.7 Plus 72.9%, Kimi K2.5 68.3% (via tabela alheia); nenhum modelo Go dez/2026 pedido aparece — [BenchLM BFCL v4](https://benchlm.ai/benchmarks/bfcl-v4)
- LiveCodeBench — lane Pass@1-COT só DeepSeek: V4 Pro 93.5%, V4 Flash 0731 91.6% (ambos lab, display-only, janela do relatório DeepSeek); bespeaks generic LiveCodeBench v6 entra no basket coding BenchLM (5%) mas sem tabela por modelo extraída aqui além de DS V4 Pro via Vals 87.5% — [BenchLM LiveCodeBench Pass@1-COT](https://benchlm.ai/benchmarks/livecodebench-pass-1-cot); [BenchLM DS V4 Pro](https://benchlm.ai/models/deepseek-v4-pro)
- BenchLM Overall/Agentic/Coding (verif. 2026-12-09, BenchAlign v6.0; Agentic 25% + Coding 25% + Reasoning 20% no Overall) — Overall: Step 5 72.5 (Estimated, 3 famílias), DeepSeek V4.1 Flash 70.7, Qwen4 Max 70.7, Kimi K3.1 Pro 70.1, GLM-5.4 63.3, Haiku 5.5 63.3, MiMo-V2.6-Pro 62.9, GPT-6 Luna 61.3, DeepSeek V4 Pro 61.0, Gemini 4 Argon 79.4 (contexto não-Go-teto); Agentic weighted: Qwen4 Max 72.9, Step 5 72.5, Kimi 71.6, DS Flash 68.5, Haiku 5.5 68.3, MiMo-Pro 67.3, Luna 63.5, GLM-5.4 62.9, DS V4 Pro 59.9; Coding: DS Flash 78.7, Step 5 76.5, Kimi 74.7, Qwen4 Max 74.7, MiniMax M4 72.6, MiMo-Pro 66.9, Haiku 5.5 66.8, Luna 62.5, DS V4 Pro 57.5 — [BenchLM](https://benchlm.ai/); [BenchLM Agentic](https://benchlm.ai/agentic); [BenchLM Coding](https://benchlm.ai/coding)
- SWE-bench oficial: Verified = 500 instâncias filtradas humanas; Bash Only = mesmo mini-SWE-agent para todos; Lite 300; Multilingual 300/42 repos/9 langs; scores são % Resolved do setup modelo+agente, não do modelo isolado — [SWE-bench](https://www.swebench.com/)

### Inferences
- Para dez/2026 Go, a evidência comparável independente concentra-se em AA Index + Terminal-Bench 4.1 (AA ou tbench) + BenchLM Agentic/Coding. SWE Verified/Pro, Aider, BFCL e LiveCodeBench são esparsos lab-reportados e não suportam ranking Go completo — qualquer tabela que os preencha todos está a inventar ou a usar antecessores.
- DeepSWE é o proxy SWE mais denso para Go em dez/2026, mas é lab-reportado na maioria — pesa menos que Terminal-Bench 4.1 independente.

### Gaps
- Aider Polyglot: sem runs públicos dez/2026 para modelos Go — não avaliar fiabilidade de edição via Aider; usar Terminal-Bench/DeepSWE.
- BFCL: sem scores v4 para Go dez/2026 na BenchLM; BFCL v3 no basket agentic (2%) sem tabela extraída por modelo Go.
- LiveCodeBench: só DeepSeek com métrica rotulada; sem janela/versão comum para os restantes.
- SWE-bench Verified/Pro: ausente para a maioria dos Go; onde existe é lab-reportado com scaffold não normalizado.
- MiniMax M4 / Step 5 em Terminal-Bench 4.1 público tbench.ai: M4 aparece no AA (56.1%) mas não na tabela tbench consultada; Step 5 só lab/AA — tratar como não-verificado independentemente.

## Q2 — Quem ganha Planner vs Executor? Diferenças significativas?

### Takeaway
Planner (raciocínio longo/decomposição): Gemini 4 Argon lidera AA (51) mas é caro/lento e o único Gemini em Go; entre open/Go puros Kimi K3.1 Pro e MiniMax M4 empatam em AA (47) com perfis opostos de custo/verbosidade. Executor (tool calls multi-step fiáveis, editar/testar): Kimi K3.1 Pro lidera Terminal-Bench 4.1 público (59.7%); em custo/eficiência executor barato, DeepSeek V4.1 Flash 1017 domina DeepSWE/coding BenchLM a $0.60/tarefa AA.

### Cited Findings
- AA Index ordena capacidade geral/planner: Gemini 4 Argon 51 > Kimi 47 = MiniMax M4 47 > Qwen4 Max 43 > GLM-5.4 42 > Step 5 40 > Haiku 5.5 37 > Grok 4.7 35 > DS Flash 1017 32 > MiMo-Pro 30 > Luna 28 > DS V4 Pro 23 — [AA leaderboard](https://artificialanalysis.ai/leaderboards/models)
- Terminal-Bench 4.1 (executor/agentic terminal independente) ordena diferente: Kimi 59.7±4.2 > Gemini Argon 55.5±2.8 > Qwen4 Max 45.2±3.5 > GLM-5.4 44.2±3.4 > Haiku 5.5 40.0±3.6 > Grok 4.7 38.8±3.6 > DS Flash 38.5±3.8 > MiMo-Pro 27.0±3.6 > Luna 15.2±2.7 > DS V4 Pro 6.7±2.5; Step 5 44.4 lab; M4 AA 56.1 não confirmado em tbench — [tbench.ai](https://www.tbench.ai/leaderboard)
- BenchLM Agentic (inclui Terminal-Bench 4.1 4%, BFCL v4 2%, MCP Atlas, Toolathlon, τ-bench etc.): Qwen4 Max 72.9, Step 5 72.5, Kimi 71.6, DS Flash 68.5, Haiku 68.3, MiMo-Pro 67.3, Luna 63.5, GLM-5.4 62.9, DS V4 Pro 59.9 — [BenchLM Agentic](https://benchlm.ai/agentic)
- BenchLM Coding (inclui DeepSWE 5%, SWE Pro 4%, LiveCodeBench v6 5%, Bug Hunt 5%): DS V4.1 Flash 78.7, Step 5 76.5, Kimi 74.7, Qwen4 Max 74.7, MiniMax M4 72.6, MiMo-Pro 66.9, Haiku 5.5 66.8, Luna 62.5, DS V4 Pro 57.5 — [BenchLM Coding](https://benchlm.ai/coding)
- Bug Hunt Bench (105 bugs plantados TS, executor de correção): DS V4.1 Flash 42.7 fixes (Max), Gemini Argon 40.7, Kimi 36.0, MiniMax M4 31.3, Grok 4.7 29.0, MiMo-Pro 22.7, Haiku 5.5 21.5, Luna 18.3; Qwen4/GLM-5.4/Step5 sem linha nas páginas — [BenchLM Kimi](https://benchlm.ai/models/kimi-3-1-pro); [BenchLM DS Flash](https://benchlm.ai/models/deepseek-v4-1-flash); [BenchLM Gemini Argon](https://benchlm.ai/models/gemini-4-argon); [BenchLM M4](https://benchlm.ai/models/minimax-m4); [BenchLM Grok](https://benchlm.ai/models/grok-4-7); [BenchLM MiMo](https://benchlm.ai/models/mimo-v2-6-pro); [BenchLM Haiku](https://benchlm.ai/models/claude-haiku-5-5); [BenchLM Luna](https://benchlm.ai/models/gpt-6-luna)
- Tool-calling proxy: DS V4 Pro Toolathlon 51.8 / Verified 74.1, MCP Atlas 73.6 (lab); MiMo-Pro Toolathlon-Verified 76.9 (lab); τ²-bench DS V4 Pro 96.2% via AA — sem harness comum Go — [BenchLM DS V4 Pro](https://benchlm.ai/models/deepseek-v4-pro); [BenchLM MiMo](https://benchlm.ai/models/mimo-v2-6-pro)
- Raciocínio longo proxy (AA-LCR, CritPt): Kimi AA-LCR 86.3% / CritPt 24.6%; MiMo-Pro 86.3% / 26.6%; DS Flash 82.7% / 24.0%; Haiku 82.7% / 18.9%; Luna 83.3% / 19.4%; DS V4 Pro 80.3% / 18.0%; Grok 4.7 76.7% / 17.7%; GLM-5.4 MLCR-AA 20.6% (AA-LCR não listado); Step 5/M4/Qwen4 sem AA-LCR nas páginas BenchLM extraídas — [BenchLM Kimi](https://benchlm.ai/models/kimi-3-1-pro); [BenchLM MiMo](https://benchlm.ai/models/mimo-v2-6-pro); [BenchLM DS Flash](https://benchlm.ai/models/deepseek-v4-1-flash)

### Inferences
- Planner recomendado por evidência: (1) Gemini 4 Argon se budget/latência permitirem — AA 51, mas $7.06/tarefa e 31.3 min; (2) Kimi K3.1 Pro — AA 47 + T-Bench público top Go; (3) MiniMax M4 — AA 47 mas 149k tokens/tarefa e sem T-Bench público confirmado, risco executor.
- Executor recomendado: (1) Kimi K3.1 Pro para qualidade terminal máxima Go; (2) DeepSeek V4.1 Flash 1017 para executor barato/rápido em volume (DeepSWE 77.0, Bug Hunt 42.7, coding BenchLM 78.7) apesar de T-Bench 4.1 só 38.5 — divergência indica força em patch, fraqueza em terminal longo; (3) Qwen4 Max como executor/agentic equilibrado (Agentic BenchLM 72.9, T-Bench 45.2) com custo AA $3.27.
- DS V4 Pro é armadilha de nome: AA 23 e T-Bench 4.1 6.7% contradizem SWE Verified lab 80.6% / LiveCodeBench 93.5% — scaffold/lab vs independente; não usar como planner/executor Go sem teste próprio. DS Flash 1017 inverte: AA 32 > Pro 23.
- Diferenças significativas: AA range Go 23–51 (2.2×); T-Bench 4.1 range 6.7–59.7% (9×) — executor separa mais que planner. CIs T-Bench ±3–4pp: Kimi vs Gemini Argon dentro de ~1–2 CI (59.7±4.2 vs 55.5±2.8 sobrepõe), Qwen/GLM/Haiku/Grok/DS Flash formam bloco 38–45% indistinguível.

### Gaps
- Sem BFCL/Aider Go não há medida limpa de fiabilidade schema/tool-call isolada; Terminal-Bench mistura planeamento+execução+harness.
- Harness confunde: tbench usa Claude Code/Codex/Antigravity/Grok Build/mini-swe-agent por modelo — não é só modelo.
- Step 5/M4 em T-Bench 4.1 independente por confirmar; rankings executor para esses dois são provisórios.

## Q3 — Tokens/tarefa e custo/tarefa AA quando disponível

### Takeaway
AA custo/tarefa varia 47× entre Go ($0.15 Luna a $7.77 Grok; Gemini Argon $7.06). Tokens output/tarefa AA variam 4.2× (Step 5 53.2k a Haiku 5.5 226k). Custo/tarefa AA não é custo Go (assinatura com allowance partilhada) — serve só para comparar verbosidade×preço list.

### Cited Findings
- AA por modelo (Index / custo USD/tarefa / output tokens/tarefa / tempo min/tarefa / TTFT s): Gemini 4 Argon High 51 / $7.06 / 116k / 31.3 / 43.3; Kimi K3.1 Pro 47 / $3.68 / 72.2k / 35.4 / 151.3; MiniMax M4 Max 47 / $1.74 / 149k / 24.8 / 89.8; Qwen4 Max 43 / $3.27 / 105k / 18.9 / 65.1; GLM-5.4 Max 42 / $5.08 / 79.4k / 14.0 / 41.1; Step 5 40 / $1.48 / 53.2k / 7.4 / 25.5; Haiku 5.5 Max 37 / $0.41 / 226k / 14.6 / 170.3; Grok 4.7 Xhigh 35 / $7.77 / 105k / 18.3 / 43.1; DS V4.1 Flash Max 32 / $0.60 / 139k / 11.0 / 30.8; MiMo-V2.6-Pro 30 / $0.26 / 121k / 37.8 / 43.7; GPT-6 Luna Max 28 / $0.15 / 75.3k / 8.2 / 42.6; DS V4 Pro Max 23 / $1.77 / n/d-extraído / 17.0 / 56.4 — [AA leaderboard](https://artificialanalysis.ai/leaderboards/models); páginas modelo AA citadas por modelo acima/abaixo
- Preço list AA ($/1M in/out): Kimi 2.00/10.00; M4 0.80/3.10; GLM-5.4 1.40/4.40; Step5 1.00/2.70; Qwen4 1.50/4.50; DS Flash 0.30/1.20; MiMo-Pro 0.43/0.87; Luna 0.10/0.50; Haiku 0.10/0.50; Grok 2.00/6.00; Gemini Argon 4.00/20.00 — [AA Kimi](https://artificialanalysis.ai/models/kimi-k3-1-pro); [AA M4](https://artificialanalysis.ai/models/minimax-m4); [AA GLM](https://artificialanalysis.ai/models/glm-5-4); [AA Step](https://artificialanalysis.ai/models/step-5); [AA Qwen](https://artificialanalysis.ai/models/qwen4-max); [AA DS Flash](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017)
- Verbosidade extrema: Haiku 226k output/tarefa (pior Go) apesar de $0.41/tarefa por preço 0.10/0.50; M4 149k e DS Flash 139k também muito verbosos; Step 5 53.2k é o mais conciso; Kimi 72.2k conciso para o nível (mediana classe 78.1k) — [AA Haiku](https://artificialanalysis.ai/models/claude-haiku-5-5); [AA Step](https://artificialanalysis.ai/models/step-5); [AA Kimi](https://artificialanalysis.ai/models/kimi-k3-1-pro)
- Terminal-Bench 4.1 tokens/custo da run completa (não por tarefa AA): Kimi 3.2B tokens/$1.1k, Haiku 12.1B/$1.0k, Grok 4.7 5.5B/$3.7k, DS Flash 8.2B/$0.2k, MiMo-Pro 7.8B/$0.3k, Luna 3.9B/$0.1k, DS V4 Pro 3.8B/$0.7k, GLM-5.4 4.0B/$1.5k, Qwen4 11.6B/$1.3k, Gemini Argon 2.8B/$1.1k — [tbench.ai](https://www.tbench.ai/leaderboard)
- Go é assinatura ($10/mês Go, $40 Plus, $20/membro Teams) com allowance mensal partilhada por modelo e limites 5h=20%/semanal=50%; preço token Go ≠ preço list AA — [OpenCode Go docs](https://opencode.ai/docs/go/)

### Inferences
- Custo-efetividade AA (Index por $): MiMo-Pro 30/$0.26 e DS Flash 32/$0.60 e Luna 28/$0.15 lideram em barato; Gemini Argon/Grok/Kimi/GLM são 10–50× mais caros por tarefa.
- Executor em volume no Go: DS Flash e MiMo-Pro pelo preço, mas MiMo-Pro é lento (37.8 min/tarefa AA, 53 tok/s) — throughput real executor pode ser pior que DS Flash (211 tok/s).
- Haiku 5.5 barato por token mas consome allowance via 226k tokens/tarefa — no Go pode esgotar quota mais depressa que Step 5/Kimi.

### Gaps
- Tokens/tarefa AA para DS V4 Pro não extraído das páginas modelo (leaderboard dá custo/tempo, não tokens lidos aqui).
- Custo Go real por tarefa depende de allowance/preço Go por modelo (console), não recolhido — AA $ é list price, não fatura Go.
- Input tokens/tarefa AA só parcial nas páginas (Kimi 10.9M, M4 22.2M, GLM 17M, Step 10.4M, Qwen 16M, DS Flash 30.6M, Haiku 23.8M, Luna 9.16M, Grok 10.4M, Gemini 11.2M, MiMo 12.1M).

## Q4 — Limitações: dados em falta, versões divergentes

### Takeaway
A maior limitação é ausência total de Aider/BFCL/LiveCodeBench comparáveis para Go dez/2026 e SWE lab-reportado com scaffolds diferentes; a segunda é divergência de versão (Terminal-Bench 2.0/2.1/4.0/4.1, AA Index v5.0.2 vs números BenchLM carregados) que pode inverter rankings se misturada.

### Cited Findings
- BenchLM declara: SWE-bench Verified display-only desde BenchAlign v5.6 por contaminação/saturação; 0/114 resultados Verified com run independente documentado (108 lab) — [BenchLM SWE Verified](https://benchlm.ai/benchmarks/swe-bench-verified)
- BenchLM BFCL v4: 0/26 com run independente (25 lab) — [BenchLM BFCL v4](https://benchlm.ai/benchmarks/bfcl-v4)
- Terminal-Bench versões não comparáveis: DS V4 Pro 67.9% (2.0 lab), 87.9% (2.1 lab) / 54.7% (2.1 Vals), 6.7% (4.1 tbench); MiMo-Pro 89.9% (2.1 lab) vs 27.0% (4.1); DS Flash 90.6% (2.1 lab) vs 38.5% (4.1); Kimi 65.7% (4.0 lab) vs 59.7% (4.1) vs AA 68.2% (4.1 AA) — [BenchLM DS Pro](https://benchlm.ai/models/deepseek-v4-pro); [BenchLM MiMo](https://benchlm.ai/models/mimo-v2-6-pro); [BenchLM DS Flash](https://benchlm.ai/models/deepseek-v4-1-flash); [BenchLM Kimi](https://benchlm.ai/models/kimi-3-1-pro)
- AA Index v5.0.2 mistura 9 evals e muda com versões (Terminal-Bench 4.1 novo, FrontierCode-AA 2.0); BenchLM Overall é BenchAlign v6.0 com pesos Agentic 25/Coding 25/Reasoning 20/Knowledge 15/Math 10/IF 5 — não somar AA+BenchLM como mesma escala — [AA Kimi](https://artificialanalysis.ai/models/kimi-k3-1-pro); [BenchLM](https://benchlm.ai/)
- Effort muda tudo: AA por effort — Luna Max 28 vs Low 10; Haiku Max 37 vs Low 19; GLM Max 42 vs Low 31; DS Flash Max 32 vs Non-reasoning 19; M4 Max 47 vs Low 40 — [AA Luna](https://artificialanalysis.ai/models/gpt-6-luna); [AA Haiku](https://artificialanalysis.ai/models/claude-haiku-5-5); [AA GLM](https://artificialanalysis.ai/models/glm-5-4); [AA DS Flash](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017); [AA M4](https://artificialanalysis.ai/models/minimax-m4)
- Cobertura desigual BenchLM (Overall conservador com cobertura parcial): Kimi 92/860, DS Flash 78, Haiku 65, DS Pro 67, Qwen4 33, MiMo 38, GLM-5.4 18, Step 5 16, M4 16 sem Overall computado — [BenchLM Kimi](https://benchlm.ai/models/kimi-3-1-pro); [BenchLM M4](https://benchlm.ai/models/minimax-m4); [BenchLM GLM](https://benchlm.ai/models/glm-5-4); [BenchLM Step](https://benchlm.ai/models/step-5)
- Step 5 BenchLM Overall é Estimated (3 source families, peso 0.72) vs Supported dos restantes — ranking #19 mais incerto — [BenchLM](https://benchlm.ai/)
- Aider parado: último run topo ago/out 2025; sem modelos Go atuais — [Aider](https://aider.chat/docs/leaderboards/)

### Inferences
- Não misturar Terminal-Bench 2.x lab com 4.1 independente: DS Pro/MiMo/DS Flash parecem excelentes em 2.1 lab e fracos em 4.1 — provável diferença de dificuldade/harness, não só regressão.
- SWE Verified lab 80%+ para antecessores (Kimi K2.6, Qwen3.7, GLM-5) não extrapola para K3.1/GLM-5.4/Qwen4 dez/2026.
- Decisão robusta exige teste próprio no Go (allowance real, latência endpoint Go vs list AA) — benchmarks externos usam endpoints/harnesses dos labs.

### Gaps
- Sem fonte primária localizada para BFCL oficial dez/2026 por modelo Go além da BenchLM; sem Aider atualizado.
- Sem SWE-bench Pro/Verified runs independentes (SWE-bench team / mini-SWE-agent Bash Only) extraídos por modelo Go — leaderboard oficial é JS/compare, não tabela scrapável aqui.
- LiveCodeBench: sem versão/janela única dez/2026 para todos.
- Preço/limite mensal Go por modelo (console) não recolhido — necessário para custo/tarefa Go real.
