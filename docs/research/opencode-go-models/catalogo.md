# Catálogo OpenCode Go — dezembro/2026

Data da investigação: 2026-12-10. Âmbito: só modelos acessíveis via assinatura OpenCode Go (provider `opencode-go/`), não Zen avulso (Console pay-as-you-go, provider `opencode/`). Fontes primárias: docs oficiais Go/Console, página Console Go, endpoint público `GET https://opencode.ai/inference/go/v1/models` (37 entradas em 2026-12-10). Artificial Analysis consultado só como corroboração de existência/contexto de alguns modelos; preços Go abaixo são oficiais OpenCode.

Incerteza geral: docs dizem explicitamente "See the current list of models… It may change as we test and add new ones" e "Usage limits may change" — [Go docs](https://opencode.ai/docs/console/go/). Preços/quota de dez/2026 podem divergir em semanas. Registar data de recolha em qualquer citação posterior. Sem acesso autenticado à Console: limites por request (rpm/tpm) não publicados — ver Gaps.

## Quais modelos estão em opencode.ai/docs/en/go/ e console Go hoje?

### Takeaway
37 IDs no endpoint Go: 31 chat (27 pagos com quota em USD + 4 free ilimitados) + 3 decision + 3 embedding. Console Go pública lista "30 models" — são os 27 pagos + 3 free (Beam/Iceman/SubQ); Muse Ember 1.1 Free e decision/embedding não aparecem nessa tabela chat, só no endpoint/docs.

### Cited Findings
- Console Go: "30 models", tabela com 27 modelos pagos + Beam Contributor, Iceman Contributor Free, SubQ Savant 1.4 Free (∞) — [Console Go](https://opencode.ai/console/go)
- Endpoint Go: 37 modelos (31 chat, 3 decision, 3 embedding) — recuperado em 2026-12-10 de `https://opencode.ai/inference/go/v1/models`; doc confirma endpoint como fonte completa com `go.monthly_usage` — [Model list API](https://opencode.ai/docs/console/api/models/); JSON bruto guardado em `go_models_raw.json` ao lado destas notas.
- Docs Go afirmam: "See the current list of models" na Console; formato OpenCode `opencode-go/<model-id>` — [Go docs](https://opencode.ai/docs/console/go/)
- Planos: Go $10/mês, Go Plus $40/mês, Go Teams $20/membro/mês (Teams = Go + $5 em cada monthly limit) — [Go docs](https://opencode.ai/docs/console/go/); [Console Go](https://opencode.ai/console/go)
- Restrições privacy por defeito: endpoints que treinam bloqueados; regiões Europe & US (Global só em workspaces sem settings guardadas, para requests da China); DeepSeek V4.x e LongCat 2.5 exigem Global; Muse Spark Contributor e Beam exigem "Allow paid endpoints that train" — [Go docs](https://opencode.ai/docs/console/go/)

Modelos chat pagos (27) — ver tabela completa na secção Preço/Contexto. Free ilimitados no Go (4 no endpoint): `beam-contributor`, `iceman-contributor-free`, `subq-savant-1.4-free`, `muse-ember-1.1-free` — os 3 primeiros ∞ na Console; Muse Ember só no endpoint/docs (release 2026-12-09) — [Console Go](https://opencode.ai/console/go); endpoint 2026-12-10.

Decision (3): `jev-1.14`, `gemini-decision-1`, `gpt-6-luna-decision`. Embedding (3): `text-embedding-3-small`, `qwen3-embedding-8b`, `gemini-embedding-2` — [Go docs](https://opencode.ai/docs/console/go/)

### Inferences
- "30 models" da Console ≠ universo Go: 30 = chat em destaque (exclui Muse Ember Free recente, 3 decision, 3 embedding). Total faturável/endpoint = 37.
- Go hoje não é só open-weight: inclui proprietários GPT-6 Luna, GPT-5.6 Luna, Grok 4.7, Claude Haiku 5.5, Gemini 4 Argon, Muse Spark Contributor — ao contrário do posicionamento histórico open models.

### Gaps
- Sem login Console: não confirmei visibilidade por workspace/região (DeepSeek/LongCat Global, Spark/Beam training opt-in, países bloqueados Beam). Baseado só em docs públicas.

## Preço input/output por 1M quando publicado; se quota dólar, custo implícito?

### Takeaway
Go não cobra por token avulso: cobra quota partilhada em USD "allowance". Cada modelo tem preço lista $/1M (mesmo que Zen/Console na maioria) e um monthly limit em USD por plano; uso real = tokens × preço ÷ monthly limit do modelo. Go $10 compra na prática $15–$200 de "list usage" conforme modelo (1.5×–20× subsídio); Go Plus $40 compra $60–$400.

### Cited Findings
- "Token prices are per 1M tokens and are the same for Go, Go Plus, and Go Teams"; exemplo oficial: $1.50 num modelo $15 = 10% allowance; $6 num modelo $60 = 10% — [Go docs](https://opencode.ai/docs/console/go/)
- Limites: 5h = 20% monthly, weekly = 50% (reset seg 00:00 UTC), monthly reset por ciclo de faturação; troca de modelo desenha da mesma allowance; resposta traz `opencode.allowance` — [Go docs](https://opencode.ai/docs/console/go/)
- Decision/embedding ao list price sem desconto: monthly = preço pago ($10 Go / $40 Plus / $15 Teams) — [Go docs](https://opencode.ai/docs/console/go/)
- Extra Usage: após limite, cai para saldo Console pay-as-you-go se ativado; Teams começa ON — [Go docs](https://opencode.ai/docs/console/go/)
- Billing: Go/Plus 3m −5%, 6m −7.5%, 12m −10% (Go 12m $108 = $9/mês; Plus 12m $432 = $36/mês); Teams só mensal — [Go docs](https://opencode.ai/docs/console/go/)
- Preços lista $/1M (input/output, cache read/write) pelo endpoint Go 2026-12-10 — tabela abaixo; divergências vs Console Zen marcadas.

| Model ID | Input $ | Output $ | Cache R $ | Cache W $ | Go $/mês* | Plus $/mês* | Teams $/mês* |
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

\* "Go $/mês" = monthly_usage nominal (valor list-price que consome 100% allowance se usado só nesse modelo), não preço pago. † cache write escalonado por TTL (30m/12h OpenAI; 5m/1h Qwen). § ≤/>272K tokens. ‡ free tier com daily limit próprio (docs Zen), não ∞ confirmado na Console Go.

Fontes preços: endpoint Go 2026-12-10 (`cost.text`); mensalidades: endpoint `go.monthly_usage` + Console (Go/Plus batem; Teams = Go+$5 confirmado no endpoint). Console estimates requests/5h (Go): Kimi K3 98, Gemini Argon 142, Qwen3.8 Max 162, Grok 4.7 169, GLM-5.4 198, Qwen4 Max 463, K3.1 Pro 588, M4 790, DS V4 Pro 1,040, Step5 1,700, Luna 5.6 2,050, GLM-5.3 2,640, Hy4 2,710, M3 3,210, MiMo Pro 3,260, Haiku 3,850, M3.1F 3,880, GPT6 Luna 4,230, Qwen3.7P 4,310, Qwen3.8F 5,400, GLM-F 6,320, LongCat 11,400, MiMo Flash 30,100, DS Flash 43,300, Spark C 45,300, Hy4 flash 60,700 — [Console Go](https://opencode.ai/console/go). 5h = 20% monthly: requests/mês ≈ 5× requests/5h se uso uniforme.

Divergências Go endpoint vs Console Zen (pay-as-you-go): GLM-5.3/DeepSeek V4.1 Flash em Zen com 60% off promocional (GLM $0.56/$1.76; DS Flash $0.12/$0.48) vs Go endpoint lista cheia $1.40/$4.40 e $0.15/$0.60 — contradiz "mesmo preço" se desconto Zen for temporário/preço efectivo; DeepSeek ambos com multiplier ×2 seg–sex 01–04 e 06–10 UTC no endpoint Go — [Console models](https://opencode.ai/docs/console/models/); endpoint Go 2026-12-10.

### Inferences
- Subsídio implícito Go ($10): 1.5× nos modelos $15 (Kimi K3, Argon, Grok, Haiku, Lunas, Qwen Max, M4, DS Pro, MiMo Pro, GLM-5.4), 2× K3.1 Pro/MiMo Flash/Spark C, 3× Qwen3.8 Flash, 6–10× Flash baratos, 20× GLM-5.3 ($200). Plus ($40) tipicamente 4× Go nos $15→$60, mas só 2×–3× nalguns (GLM-5.3 400=2×, Step5/M3 180=3×, K3.1 120=2×) — Plus não é uniforme ×4.
- "Custo implícito por 1M" no plano = preço lista ÷ (monthly÷preço pago): ex. GLM-5.3 no Go custa efectivamente lista/20; Kimi K3 lista/1.5. Comparar modelos Go por monthly limit, não por lista.
- Sem rpm/tpm publicados: throughput limitado por allowance USD (20%/50%/100%), não por tokens/min. Estimativas Console assumem padrão de request típico Go (muito cache read), variam com mix.

### Gaps
- Rpm/tpm por modelo/plano: nenhuma fonte oficial encontrada (docs, Console, endpoint `limit` só traz context/output). Provável rate-limit opaco/anti-abuso, não SLA.
- Beam/Iceman/SubQ ∞: limites reais anti-abuso não publicados; "∞" na Console pode não ser ilimitado literal.
- Preço efectivo Extra Usage/Zen em modelos com promo (GLM/DS 60% off, Gemini Flash 50% até 2026-12-31) pode mudar quota Go se lista mudar.

## Context window por modelo

### Takeaway
Padrão 1M tokens em quase todo o chat pago; Grok 4.7 exceção (500K), Iceman Free 262K, SubQ Free 4M (outlier). Decision/embedding muito menores.

### Cited Findings
- `limit.context`/`limit.output` do endpoint Go 2026-12-10 (contexto total combina input+output — [Model list API](https://opencode.ai/docs/console/api/models/)):

| Model ID | Context | Output máx |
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

Fonte única: `limit` no endpoint Go (JSON bruto ao lado). Artificial Analysis corrobora existência 1M/4M para vários (ex. Muse Ember 1.1, DeepSeek V4.1 Flash 1017) mas não substitui endpoint — [Artificial Analysis](https://artificialanalysis.ai/models).

### Inferences
- Contexto não diferencia custo Go: modelos 1M com monthly $15 (K3) vs $200 (GLM-5.3) — quota, não janela, é o recurso escasso.
- SubQ 4M free é o único >1.05M; útil para tarefas long-context, mas free/limited-time, sem garantia.

### Gaps
- Contexto efectivo via tradução de APIs (OpenCode traduz protocolos) pode ser menor que nativo em alguns harnesses; não documentado modelo a modelo.

## Alguma mudança recente vs dez/2025? Novos modelos?

### Takeaway
Mudança radical em 2026: de 14 modelos open-weight $10-beta (snapshot mai/2026, quota única $60) para 37 IDs, 3 planos, quotas por modelo e proprietários dentro do Go. Dez/2025 sem snapshot Wayback — comparação directa dez/2025 não verificável; inferência por release_dates do endpoint (todos os chat Go actuais têm release ≥2026-04-24).

### Cited Findings
- Snapshot Wayback 2026-05-04 da página Go (mais antigo disponível; nenhum snapshot dez/2025–fev/2026 encontrado via CDX): "$5 first month, then $10/month… currently in beta"; 14 modelos: GLM-5, GLM-5.1, Kimi K2.5, K2.6, MiMo-V2-Pro, MiMo-V2-Omni, MiMo-V2.5-Pro, MiMo-V2.5, MiniMax M2.5, M2.7, Qwen3.5 Plus, Qwen3.6 Plus, DeepSeek V4 Pro, DeepSeek V4 Flash; limites únicos 5h $12 / weekly $30 / monthly $60 — [Wayback 2026-05-04](http://web.archive.org/web/20260504120830/https://opencode.ai/docs/en/go/) (directo: https://web.archive.org/web/20260504120830/https://opencode.ai/docs/en/go/)
- Dez/2026: planos Go $10 / Plus $40 / Teams $20-membro; billing 3/6/12m com desconto; quotas por modelo ($15–$200); 5h=20%, weekly=50% — [Go docs](https://opencode.ai/docs/console/go/)
- Release dates endpoint (nov–dez/2026, "New" na Console): LongCat-2.5 2026-11-02, Hy4 2026-11-04, Gemini Decision 1 2026-11-11, Qwen4 Max 2026-11-16, Hy4 flash + Step 5 2026-11-30, Beam Contributor 2026-12-01, GLM-5.4 + MiniMax M4 2026-12-03, SubQ Savant 2026-12-06, Muse Ember 1.1 Free 2026-12-09 — endpoint 2026-12-10; Console marca "New/New Limited time" em GLM-5.4, M4, Step 5, Hy4 flash, Beam, SubQ — [Console Go](https://opencode.ai/console/go)
- Deprecados Zen 2026 relevantes ao Go antigo: Kimi K2.7 Code 2026-12-01, LongCat-2.0 2026-11-22, GLM-5.2/5.1 2026-11-19, DeepSeek V4 Flash 2026-10-26, GLM-5 2026-05-14, Kimi K2.5 2026-08-05, MiniMax M2.5 2026-08-05, GLM-4.7/4.6 e MiniMax M2.1 mar/2026, Qwen3 Coder 480B 2026-02-06 — [Console models](https://opencode.ai/docs/console/models/)
- Changelog OpenCode dez/2026 regista apenas consumo de modelos (ex. Go usage em /usage, fallback decisões), sem anúncio de catálogo Go como feature — [Changelog](https://opencode.ai/changelog)

### Inferences
- vs dez/2025 (inferido, não observado): Go nasceu open-only e beta; dez/2026 é mainstream multi-plano com proprietários americanos dentro (OpenAI Luna, Anthropic Haiku, Google Argon, xAI Grok, Meta Spark/Ember) — quebra de posicionamento "open coding models" dos docs actuais (título Go ainda diz open, catálogo já não).
- Renovação quase total do catálogo: nenhum dos 14 de mai/2026 permanece com mesmo ID no Go dez/2026 excepto DeepSeek V4 Pro (K2.x→K3.x, GLM-5.x→5.3/5.4, MiMo-V2→V2.6, M2.x→M3/M4, Qwen3.5/3.6 Plus→3.7/3.8, DS V4 Flash→V4.1 Flash).
- Novos vectores dez/2026: contributor/free tiers com troca de dados (Beam, Spark, Iceman), decision models System One, embeddings incluídos, StepFun Step 5 e Tencent Hy4 como novas famílias, e quota promocional "Step 5 gets higher usage limits for a limited time" na Console.

### Gaps
- Dez/2025 exacto: Wayback CDX sem snapshots `opencode.ai/docs/en/go/` nem `opencode.ai/console/go` entre nov/2025–fev/2026; endpoint actual só traz release_date do modelo, não data de entrada no Go. Não afirmar lista dez/2025 como facto.
- Data de lançamento dos planos Plus/Teams e de cada modelo no Go (vs release do modelo) não publicada nas fontes consultadas.
- Artificial Analysis não publica preços Go (só preços API/provedor); não usado para quota/preço Go.

## Zen vs Go — diferenças (síntese para restantes questões)

### Takeaway
Zen (Console, `opencode/`) = pay-as-you-go por token sem subscrição, catálogo largo proprietário + open; Go (`opencode-go/`) = assinatura com allowance USD partilhada, catálogo curado 37 IDs, subsídio 1.5×–20× sobre lista, limites 5h/semanal/mensal, Extra Usage opcional para exceder via saldo Zen.

### Cited Findings
- Zen: "You are charged per request and can add credits"; tabela preços por 1M com tiering por tamanho de contexto (ex. GPT-6 Luna ≤/>272K, Grok ≤/>200K, Haiku ≤/>100K) para a maioria proprietária — [Console models](https://opencode.ai/docs/console/models/)
- Zen inclui modelos fora do Go: GPT-6.2/6.1/6 Sol/Astra, GPT-5.x/Codex, Claude Opus/Sonnet/Fable, Gemini Neon/Carbon/Hydrogen e Flash 3.x, Grok 4.5/4.6/Build, Muse Ember/Wonder pagos, Kimi K2.5/K2.6, Mistral Large, Amazon Ergo, imagens/vídeo, mais embeddings que o Go — [Console models](https://opencode.ai/docs/console/models/)
- Sobreposição parcial: GLM-5.3/Flash, Kimi K3/K3.1 Pro, Qwen3.8 Max/Flash, DeepSeek V4 Pro/V4.1 Flash, MiniMax M3, Grok 4.7, GPT-6/5.6 Luna, Haiku 5.5, Gemini Argon, Spark 1.2/1.3 (Zen pago sem "Contributor" no nome, $1.25/$4.25 vs Go Contributor $0.10/$0.20 com treino) — [Console models](https://opencode.ai/docs/console/models/); endpoint Go.
- Regras livres Zen: free-tier chat exige OpenCode; pagos/Go funcionam noutros clientes — [Console models](https://opencode.ai/docs/console/models/)
- Clientes Go exigem tráfego coding-agent + user-agent próprio + `x-opencode-session` (excepto decision/embedding); validados OpenCode, Claude Code, Codex, Hermes, Pi, etc. — [Go docs](https://opencode.ai/docs/console/go/)

### Inferences
- Escolher Go quando: uso repetido em modelos do catálogo Go e quota $15–$200/mês × preço pago ($10/$40) compensa vs pay-as-you-go Zen; escolher Zen quando: precisa modelo fora do Go, controlo por token, ou promoções Zen (ex. GLM/DS 60% off) tornam lista Zen mais barata que quota Go $15 apertada.
- Spark Contributor no Go ≠ Spark Zen: mesmo nome base, Go $0.10/$0.20 vs Zen $1.25/$4.25 (12.5×/21× menor) em troca de treino — não intercambiáveis sem opt-in privacidade.

### Gaps
- Zen antigo (pré-rebrand Console) vs dez/2025: docs actuais usam "Console/OpenCode Models"; histórico de preços Zen dez/2025 não recolhido (fora do âmbito Go-only pedido).
