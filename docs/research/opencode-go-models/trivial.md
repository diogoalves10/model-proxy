# Modelo mais barato e suficiente para tarefas supersimples — OpenCode Go (dez/2026)

## Candidatos Go flash/luna/mini: preços, contexto, limites Go

### Takeaway
Hy4 Flash tem menor preço por 1M no Go; Muse Spark Contributor tem menor custo por tarefa trivial entre os nomeados se aceitar treino/região limitada. Step 5 não é flash barato — é flagship $1.00/$2.70. GPT-6 Luna não é o mais barato por 1M nem por tarefa.

### Cited Findings
- GPT-6 Luna (Go): $0.10 in / $0.50 out por 1M, cache read $0.01, contexto 1.05M (input 922K, output 128K), monthly_usage Go $15, reasoning effort none–max, structured_output true — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- DeepSeek V4.1 Flash 1017 (Go): $0.15 in / $0.60 out (AA lista $0.30/$1.20; Go aplica desconto ~50%), cache read $0.003, contexto 1M/output 384K, Go monthly $100, reasoning low/high/max — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models); AA confirma $0.30/$1.20 lista — [Artificial Analysis DeepSeek V4.1 Flash 1017](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017)
- MiniMax M3.1 Flash (Go): $0.15/$0.60, cache $0.015, contexto 1M/output 524K, Go monthly $20, reasoning low–max — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- MiMo-V2.6-Flash (Go): $0.14/$0.28, cache $0.0028, contexto ~1.05M/output 131K, Go monthly $60 — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Step 5 (Go): $1.00/$2.70, cache $0.10, contexto 1M/output 65K, Go monthly $60 (limitado/promocional) — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models); AA confirma $1.00/$2.70 — [Artificial Analysis Step 5](https://artificialanalysis.ai/models/step-5)
- Hy4 Flash (Go, "outros flash"): $0.07/$0.281, cache $0.003, contexto ~1.05M/output 65K, Go monthly $100, reasoning none/high — menor preço absoluto entre chat Go pagos — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- GLM-5.3-Flash (Go): $0.15/$0.50, cache $0.03, contexto 1M/output 131K, Go monthly $60 — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Qwen3.8 Flash (Go): $0.15/$0.47, cache read $0.016/write $0.20, contexto 1M/output 131K, Go monthly $30 — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Claude Haiku 5.5 (mini/Haiku): $0.10/$0.50 (sobe para $0.50/$2.50 >100K ctx), contexto 1M/output 128K, Go monthly $15 — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Muse Spark 1.2/1.3 Contributor (Go): $0.10/$0.20, cache $0.002, contexto 1.05M/output 131K, Go monthly $60, `training:true`, regiões limitadas — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- GPT-5.6 Luna (Go, antecessor): $0.20/$1.20, contexto 1.05M, Go monthly $15 — dominado por GPT-6 Luna em preço — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Plano Go: $10/mês, limites partilhados 5h/weekly/monthly; cada modelo tem monthly limit em $ (ex. Luna $15 vs Hy4 Flash $100) — usar só um modelo esgota fração diferente do allowance — [OpenCode Go docs](https://opencode.ai/docs/go/); estimativas requests/5h por modelo na consola — [OpenCode Go console](https://opencode.ai/console/go)
- Todos os candidatos têm contexto ≥1M: contexto não diferencia para tarefas curtas; diferencia preço de input longo e limites de quota — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)

### Inferences
- Ordenar só por $/1M output: Hy4 Flash ($0.281) < MiMo Flash ($0.28≈empate) < Spark Contributor ($0.20, mas treino) < GPT-6 Luna/Haiku/GLM Flash ($0.50) < DeepSeek Go/MiniMax ($0.60) << Step 5 ($2.70).
- Ordem por input+output blended para prompt curto (500 in/100 out e 2000 in/300 out) ver secção seguinte. Step 5 fica 8–12× mais caro que Luna/MiMo mesmo com quota promocional $60: quota maior ≠ custo por tarefa menor.
- DeepSeek V4.1 Flash no Go é metade do preço AA lista; comparar com preço AA directo sobrestima custo Go 2×. Multiplicador peak weekday 2× em DeepSeek (ver endpoint) pode anular desconto em horas 01–04/06–10 UTC — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)

### Gaps
- Página AA dedicada Hy4 Flash e Qwen3.8 Flash devolveu 404 em dez/2026; sem TTFT/speed/verbosity AA verificáveis para esses dois. Não inventar.
- Preços Go mudam; endpoint é fonte primária em dez/2026, consola pode divergir de AA lista.

## Qual é realmente mais barato total para output curto? Verbosidade penaliza?

### Takeaway
Com `max_tokens` apertado e effort mínimo/none, Hy4 Flash (~$0.000063/título, $0.000224/resumo) e Spark Contributor (~$0.000070/$0.000260) ganham. Sem controlo de reasoning, verbosidade/reasoning tokens dominam: custo AA por tarefa II inverte ranking (MiMo $0.13 e Ember $0.077 vs MiniMax $0.49, DeepSeek $0.60).

### Cited Findings
- Custo ilustrativo calculado (500 tok in + 100 out): Hy4 Flash $0.000063, Spark $0.000070, MiMo $0.000098, GPT-6 Luna/Haiku $0.000100, Qwen Flash $0.000122, GLM Flash $0.000125, DeepSeek Go/MiniMax $0.000135, Step 5 $0.000770 — derivado de preços Go acima [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Custo ilustrativo (2000 in + 300 out): Hy4 Flash $0.000224, Spark $0.000260, MiMo $0.000364, Luna/Haiku $0.000350, Qwen $0.000441, GLM $0.000450, DeepSeek/MiniMax $0.000480, Step 5 $0.002810 — derivado de preços Go acima [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- AA custo por tarefa Intelligence Index (tarefas longas/agentic, inclui reasoning): MiMo-V2.6-Flash $0.13, GPT-6 Luna ~$0.15 (max), MiniMax M3.1 Flash $0.49, GLM-5.3-Flash $0.58, DeepSeek V4.1 Flash 1017 $0.60, Haiku 5.5 $0.41, Step 5 $1.48 — [AA MiMo](https://artificialanalysis.ai/models/mimo-v2-6-flash); [AA GPT-6 Luna](https://artificialanalysis.ai/models/gpt-6-luna); [AA MiniMax M3.1 Flash](https://artificialanalysis.ai/models/minimax-m3-1-flash); [AA GLM-5.3 Flash](https://artificialanalysis.ai/models/glm-5-3-flash); [AA DeepSeek 1017](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017); [AA Step 5](https://artificialanalysis.ai/models/step-5)
- Verbosidade AA (output tok/tarefa II): Step 5 53.2K (conciso), GPT-6 Luna max 75.3K / low 3.3K / non-reasoning 10.1K, MiMo 132K, GLM Flash 134K, MiniMax 138K, DeepSeek 1017 max 139K / high 110K / non-reasoning 65.4K, Haiku max 226K — prova que effort controla tokens 10–20× — [AA GPT-6 Luna](https://artificialanalysis.ai/models/gpt-6-luna); [AA DeepSeek 1017](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017); [AA MiMo](https://artificialanalysis.ai/models/mimo-v2-6-flash); [AA MiniMax](https://artificialanalysis.ai/models/minimax-m3-1-flash); [AA Step 5](https://artificialanalysis.ai/models/step-5)
- AA define custo/tarefa II como soma input+cache+reasoning+answer ponderada — reasoning tokens contam ao preço de output, logo modelo "barato por 1M" mas verboso em reasoning fica caro — [AA GPT-6 Luna](https://artificialanalysis.ai/models/gpt-6-luna); metodologia resumida em [AA models](https://artificialanalysis.ai/models)
- Quota Go inverte leitura pay-as-you-go: Hy4 Flash/DeepSeek têm $100/mês Go vs Luna/Haiku $15/mês, MiniMax Flash só $20/mês — a mesma tarefa consome fração muito menor do allowance em Hy4 Flash/DeepSeek — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models); [OpenCode Go console](https://opencode.ai/console/go)

### Inferences
- Para output curto forçado (título/commit/extração, ≤150 tok, effort none/low/minimal, `max_tokens`): ranking = preço/1M. Vencedor permanente prático: Hy4 Flash; se rejeitar modelo sem AA speed, MiMo-V2.6-Flash ($0.28 out) ou GPT-6 Luna low/none ($0.10/$0.50) são seguintes verificáveis.
- Para resumo/FAQ sem limite de reasoning: penalidade verbosidade 2–4× (MiniMax/DeepSeek/GLM geram ~135K tok II vs Step 53K, Luna low 3.3K). Mitigação obrigatória: effort=none/low, prompt "responde só X", `max_tokens`. Sem isso, "mais barato por 1M" é irrelevante.
- Custo por tarefa AA não é custo por tarefa trivial: II usa tarefas longas multi-step; extrapolar $0.13–$1.48 para título curto sobrestima 1000×. Usar fórmula acima com Go prices.
- Spark Contributor só ganha se aceitar `training:true` + região limitada; caso contrário Hy4 Flash é ganhador limpo em preço e quota.

### Gaps
- Sem medição AA de reasoning tokens em tarefas triviais curtas; gap entre II (max) e uso real low/none não quantificado por fonte primária.
- Hy4 Flash: sem dados AA speed/verbosity; risco desconhecido de reasoning escondido mesmo em effort none/high (só tem none/high, sem low).

## Latência: tokens/s e time-to-first-token

### Takeaway
Em effort mínimo, GPT-6 Luna low/non-reasoning e DeepSeek non-reasoning são mais rápidos em TTFT (~0.9–1.9s). Em effort max/default, todos explodem para 25–170s TTFT — latência trivial exige effort baixo, não modelo "flash" no nome.

### Cited Findings
- GPT-6 Luna AA: output 153 tok/s (max), 122 tok/s (low), 117 tok/s (non-reasoning); TTFT answer 42.61s (max), 1.85s (low), 1.46s (non-reasoning); tempo/tarefa II 0.4 min (low) vs 8.2 min (max) — [AA GPT-6 Luna](https://artificialanalysis.ai/models/gpt-6-luna)
- DeepSeek V4.1 Flash 1017 AA: 211 tok/s (max), 223 (high), 209 (non-reasoning); TTFT 30.79s (max), 14.90s (high), 0.87s (non-reasoning) — [AA DeepSeek 1017](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017)
- MiniMax-M3.1-Flash AA (só max publicado): 129 tok/s, TTFT 44.84s, 17.9 min/tarefa II — [AA MiniMax M3.1 Flash](https://artificialanalysis.ai/models/minimax-m3-1-flash)
- MiMo-V2.6-Flash AA: 36 tok/s, TTFT 37.89s, 60.4 min/tarefa II (mais lento do conjunto), apesar de "Flash" — [AA MiMo](https://artificialanalysis.ai/models/mimo-v2-6-flash)
- GLM-5.3-Flash AA (max): 59 tok/s, TTFT 80.97s, 37.9 min/tarefa II — [AA GLM-5.3 Flash](https://artificialanalysis.ai/models/glm-5-3-flash)
- Step 5 AA: 119 tok/s, TTFT 25.46s, 7.4 min/tarefa II — [AA Step 5](https://artificialanalysis.ai/models/step-5)
- Haiku 5.5 AA: 257 tok/s (max) mas TTFT 170.31s (max), 5.75s (low); tempo/tarefa 2.2 min (low) vs 14.6 min (max) — [AA Haiku 5.5](https://artificialanalysis.ai/models/claude-haiku-5-5)
- Reasoning effort disponível: Luna none–max, DeepSeek low/high/max, MiniMax low–max, MiMo reasoning sem effort listado, GLM low/high/max, Hy4 only none/high — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)

### Inferences
- Nome "Flash" ≠ baixa latência em AA: MiMo Flash é o mais lento em tok/s; GLM Flash TTFT 81s em max. Para trivial, escolher por TTFT em effort mínimo, não por nome.
- Ordem prática trivial (effort none/low): DeepSeek non-reasoning (0.87s TTFT, 209 tok/s) ≈ Luna non-reasoning/low (1.46–1.85s, 117–122 tok/s) << resto em max/default. MiMo/MiniMax/GLM só competitivos se effort baixo forçar TTFT curto — não comprovado em AA (MiMo sem effort granular no Go endpoint).
- Output curto (100 tok) a 120–220 tok/s = 0.5–0.8s geração; TTFT reasoning domina latência total. Logo `effort=none/low` vale mais que diferença de tok/s.

### Gaps
- Sem TTFT AA para Hy4 Flash, Qwen3.8 Flash, Spark Contributor em dez/2026 (páginas 404 ou não medidas).
- Speed AA é por provider próprio/median, não necessariamente endpoint Go OpenCode; pode divergir.

## Quando trivial falha vs fast — suficiência

### Takeaway
Para as 6 tarefas listadas, nenhum candidato "falha por inteligência" se effort e formato forem controlados; falhas reais são verbosidade, formato/tool-call e alucinação em FAQ. Intelligence Index 27–32 dos flash já excede largamente o necessário.

### Cited Findings
- Intelligence Index AA: DeepSeek 1017 max 32/high 29/non-reasoning 19, MiniMax M3.1 Flash 29, GLM Flash 28, MiMo Flash 27, GPT-6 Luna max 28/medium 18/low 10/non-reasoning 9, Haiku 5.5 max 37/low 19, Step 5 40 — [AA DeepSeek 1017](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017); [AA GPT-6 Luna](https://artificialanalysis.ai/models/gpt-6-luna); [AA MiMo](https://artificialanalysis.ai/models/mimo-v2-6-flash); [AA MiniMax](https://artificialanalysis.ai/models/minimax-m3-1-flash)
- Terminal-Bench 4.1 (agentic coding, proxy exigência): Luna max 12.6%, DeepSeek 1017 max 32.3%, MiMo 23.7%, MiniMax 25.8% — mesmo modelo "fraco" low/non-reasoning mantém capacidade base para texto curto, mas não medido em trivial — [AA GPT-6 Luna](https://artificialanalysis.ai/models/gpt-6-luna); [AA DeepSeek 1017](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017); [AA MiMo](https://artificialanalysis.ai/models/mimo-v2-6-flash)
- Não-hallucination AA-Omniscience: MiMo 47.8%, DeepSeek 1017 35.9%, Luna max 20.7%, MiniMax 6.3% — risco principal em FAQ/resumo é inventar, não raciocínio — [AA MiMo](https://artificialanalysis.ai/models/mimo-v2-6-flash); [AA MiniMax](https://artificialanalysis.ai/models/minimax-m3-1-flash); [AA GPT-6 Luna](https://artificialanalysis.ai/models/gpt-6-luna)
- Structured output: Luna, DeepSeek, MiMo, GLM Flash, Hy4 Flash, Qwen Flash têm `structured_output:true`; MiniMax M3.1 Flash e Step 5 não listam — relevante para classificar/extrair nome ficheiro — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Capabilities: Luna e Haiku têm tools strict/search; DeepSeek/MiMo/GLM têm tools; MiniMax só tools auto — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)

### Inferences
- Títulos/commit messages/extrair nome: qualquer flash/luna em effort none/low basta; falha típica = devolver explicação longa ou markdown extra. Corrigir com prompt imperativo + `max_tokens` + structured output, não com modelo maior.
- Classificar: maior risco = label fora do conjunto. Exigir enum/structured output; Luna/MiMo/DeepSeek/Hy4 preferíveis a MiniMax/Step5 por esse campo.
- Resumos: suficiência depende de não alucinar factos; modelos com non-hallucination baixa (MiniMax 6.3%) exigem grounding no texto fornecido e citação/quote.
- FAQ código: única tarefa onde inteligência conta um pouco (precisa conhecimento API). DeepSeek 1017 non-reasoning II 19 e Luna low II 10 podem falhar perguntas subtis; manter effort low/medium aqui, none só para FAQ trivial lookup no próprio código/contexto.
- Fast (Step 5/Haiku) só "necessário" quando: ferramenta/agentic multi-step, raciocínio encadeado, ou precisão factual alta. Para as 6 tarefas com contexto curto e tool calls não críticos, pagar 5–10× por Step 5 não compra qualidade proporcional.

### Gaps
- Sem benchmark público específico para títulos/commit/extração/FAQ-trivial nestes modelos; inferência a partir de II + Terminal-Bench + hallucination é proxy, não medição directa.
- Sem taxa de erro de formato (JSON inválido, label inválida) por modelo em tarefas curtas.

## Muse Ember grátis até 2026-12-15 vs foco Go permanente

### Takeaway
Ember 1.1 Free no Go é $0 durante promoção limitada, com quota separada — sempre vence enquanto durar. AA lista preço Meta $0.07/$0.35 e II 41, mas Go endpoint mostra $0/free; não planear permanente nele.

### Cited Findings
- Muse Ember 1.1 Free (Go): $0 in/out, contexto ~1.05M/output 270K, reasoning minimal–max, structured_output true, `training:false`, regiões limitadas, monthly_usage null (free), descrição "free for a limited time", release 2026-12-09 — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Go docs: Muse Ember 1.1 Free "Free for a limited time", retenção 30 dias, sem treino, disponibilidade sujeita à Geographic Use Policy Meta — [OpenCode Go docs](https://opencode.ai/docs/go/)
- AA Muse Ember 1.1 (Max, lista Meta): II 41, $0.07/$0.35, blended $0.0504, 312 tok/s, TTFT 10.83s, 5.1 min/tarefa II, $0.0773/tarefa II, 95.9K output tok/tarefa II, contexto 1M, Terminal-Bench 4.1 54.0% — [AA Muse Ember 1.1](https://artificialanalysis.ai/models/muse-ember-1-1)
- Pedido refere grátis até 2026-12-15 (não confirmado nas fontes acima além de "limited time"); Go endpoint não publica data fim — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)

### Inferences
- Enquanto free: usar Ember 1.1 Free para trivial (custo $0, não consome allowance Go pago, II 41 >> flash). Depois de 2026-12-15/promo acabar: fallback permanente = Hy4 Flash (preço) ou MiMo/Luna (AA speed verificada).
- Se promo acabar e preço voltar à lista AA $0.07/$0.35, Ember ficaria comparável em $/tarefa trivial a Hy4 Flash ($0.000070 vs $0.000063 em 500/100) com inteligência muito superior — mas isso é especulação até Go publicar preço pago; não assumir.
- Ember free não resolve permanência: quota/features podem mudar sem aviso; desenho com fallback automático para Hy4 Flash/Luna é obrigatório.

### Gaps
- Data exacta de fim (2026-12-15) não confirmada em fonte primária Go/AA consultada; tratar como prazo do pedido, não facto verificado.
- Preço pós-promoção no Go desconhecido; AA lista Meta ≠ preço Go futuro.
- TTFT Ember em effort mínimo não publicado por AA (só max 10.83s); em max já é mais rápido que flash max, mas trivial deve usar minimal/low.

## Recomendação operacional (síntese para escritor)

### Takeaway
Padrão permanente: Hy4 Flash como default barato; GPT-6 Luna none/low como alternativa verificada AA; DeepSeek non-reasoning quando latência TTFT manda. Ember Free só como bónus temporário.

### Cited Findings
- Hy4 Flash menor $/1M Go ($0.07/$0.281) e maior quota útil ($100/mês) entre pagos baratos — [OpenCode Go models endpoint](https://opencode.ai/inference/go/v1/models)
- Luna low/non-reasoning TTFT 1.46–1.85s e 3.3–10.1K tok II vs max 42.6s/75.3K — effort é a alavanca — [AA GPT-6 Luna](https://artificialanalysis.ai/models/gpt-6-luna)
- DeepSeek non-reasoning TTFT 0.87s, II 19 — suficiente para trivial e mais inteligente que Luna low — [AA DeepSeek 1017](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017)

### Inferences
- Default trivial (título, commit, extrair nome, classificar com enum): Hy4 Flash effort none, `max_tokens` 30–150, structured output quando disponível. Fallback se formato falhar: GPT-6 Luna none/low ou MiMo-V2.6-Flash.
- Resumo/FAQ com contexto curto: Hy4 Flash none/low curto; se resposta pareça alucinada ou rasa, subir para DeepSeek high ou Luna medium só nessa chamada — não mudar default global.
- Latência crítica interactiva (UI): DeepSeek V4.1 Flash non-reasoning ou Luna non-reasoning; evitar MiMo Flash (36 tok/s AA) e GLM Flash max (81s TTFT) sem effort baixo comprovado.
- Nunca Step 5 para trivial: $1.00/$2.70 = 8–12× custo, II 40 desnecessário, sem structured_output listado.
- Ember 1.1 Free: usar até fim da promo; implementar switch automático para Hy4 Flash/Luna em 2026-12-15.

### Gaps
- Hy4 Flash sem AA speed/TTFT/verbosity: validar empiricamente em 20–50 chamadas triviais (latência p50/p95, tokens reasoning, taxa formato) antes de tornar default único.
- DeepSeek peak multiplier 2× weekday pode encarecer em janelas UTC específicas; Hy4/Luna sem multiplicador listado são mais previsíveis.
