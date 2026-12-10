# llm-gateway — Plano

Proxy local que usa a subscrição **OpenCode Go** como provider de LLMs e expõe:

- `/v1/messages` (formato Anthropic), para o **Claude Code**;
- `/v1/chat/completions` (formato OpenAI), para os **agentes próprios**.

Base: **LiteLLM Proxy** (Python 3.12, sem Docker; o ambiente atual não tem `uv` nem `docker`).

---

## Execução com subagents

**Regra:** as tarefas independentes entre si correm em paralelo, cada uma num subagent. O agente principal só orquestra: divide o trabalho, junta os resultados, decide e valida.

**Modelos permitidos para subagents:** no máximo **Sonnet**. Nunca usar Opus nem nenhum modelo acima de Sonnet num subagent.

- `haiku`: pesquisa simples, leitura de docs, ficheiros mecânicos (boilerplate, `.gitignore`, `.env.example`).
- `sonnet`: código com lógica (hooks, scripts de eval), síntese de pesquisa, review.
- Ao lançar um subagent, passar `model` explicitamente. Não confiar no default, que pode herdar um modelo acima de Sonnet. Não usar `subagent_type: "fork"`, porque ignora o `model` e herda o modelo do principal.

**Regras de delegação:**

- Cada subagent recebe um prompt autocontido: objetivo, ficheiros que pode tocar, formato do output e critério de feito.
- Dois subagents concorrentes nunca editam o mesmo ficheiro.
- Uma tarefa que depende do resultado de outra espera por ela. Não se lança em paralelo.
- Os outputs voltam ao principal como resumo curto (factos, paths, decisões), não como dumps.
- Ações com credenciais (criar a subscrição, gerar keys) ficam com o utilizador, nunca com um subagent.

---

## Fase 1 — MVP: Claude Code + endpoint partilhado

**Objetivo:** o Claude Code funciona através do proxy, e qualquer agente consome o mesmo endpoint com uma key.

### 1.1 Estrutura

```
<repo>\
├─ PLAN.md
├─ README.md            # como arrancar e ligar clientes
├─ .env                 # OPENCODE_API_KEY, LITELLM_MASTER_KEY (fora do git)
├─ .env.example
├─ .gitignore           # .env, .venv, logs
├─ requirements.txt     # litellm[proxy] com versão fixa
├─ config.yaml          # model_list + settings do LiteLLM
├─ scripts\
│  ├─ start.ps1         # ativa o venv, carrega o .env e arranca na porta 4000
│  ├─ claude-gw.ps1     # define ANTHROPIC_* e lança o `claude`
│  └─ smoke-test.ps1    # testa /v1/models, /v1/chat/completions e /v1/messages
└─ examples\
   └─ agent_openai.py   # agente mínimo com o SDK OpenAI apontado ao proxy
```

### 1.2 Passos

1. Criar a subscrição OpenCode Go e gerar a API key em `opencode.ai/auth` (Console). Uma key Zen não serve.
2. Confirmar a base URL atual na doc oficial do Go. As fontes divergem entre `https://opencode.ai/zen/go/v1` e `https://opencode.ai/inference/go/openai/v1`. Testar com `curl <base>/models -H "Authorization: Bearer $KEY"`.
3. Registar, para cada modelo, qual endpoint usa (`/chat/completions`, `/messages` ou `/responses`). Isto define o prefixo LiteLLM (`openai/…` ou `anthropic/…`). Confirmar também se existe o provider nativo `opencode_go/` no LiteLLM.
4. `python -m venv .venv` e `pip install -r requirements.txt`.
5. Escrever o `config.yaml` com 1–2 modelos e aliases estáveis (`planner`, `executor`, `fast`). Os clientes só conhecem os aliases, nunca o nome real do modelo. Isto prepara a Fase 2.
6. Definir `LITELLM_MASTER_KEY`. As *virtual keys* por cliente exigem Postgres, por isso o MVP usa só a master key. As virtual keys ficam para depois do MVP.
7. Escrever o `claude-gw.ps1`:
   - `ANTHROPIC_BASE_URL=http://localhost:4000`
   - `ANTHROPIC_AUTH_TOKEN=<master key>`
   - `ANTHROPIC_MODEL=planner` e `ANTHROPIC_DEFAULT_OPUS_MODEL=planner`
   - `ANTHROPIC_DEFAULT_SONNET_MODEL=executor`
   - `ANTHROPIC_DEFAULT_HAIKU_MODEL=fast` (`ANTHROPIC_SMALL_FAST_MODEL` está obsoleta)
   - `CLAUDE_CODE_SUBAGENT_MODEL=executor`
   - `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` e `CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS=1`
8. Smoke test: chamada OpenAI, chamada Anthropic e uma sessão curta do Claude Code com tool calls (ler um ficheiro e editá-lo).
9. Exposição na LAN (opcional): fazer bind em `0.0.0.0` só se for preciso usar o proxy noutra máquina. Nesse caso, exigir virtual keys e abrir a firewall só para a rede local. Nunca expor à internet.

### 1.2.1 Paralelização da Fase 1

| Lote | Subagents em paralelo | Modelo | Depende de |
|---|---|---|---|
| A — pesquisa | (a) base URL atual + endpoint por modelo do Go, na doc oficial · (b) provider `opencode_go/` no LiteLLM + tradução `/v1/messages`, na doc do LiteLLM · (c) variáveis `ANTHROPIC_*` do Claude Code para gateways | haiku | — |
| B — scaffolding | (a) `.gitignore`, `.env.example`, `requirements.txt` · (b) `scripts/start.ps1` + `scripts/claude-gw.ps1` · (c) `scripts/smoke-test.ps1` · (d) `examples/agent_openai.py` | haiku (a), sonnet (b–d) | A |
| C — config | `config.yaml` + `README.md` | sonnet | A, B |
| D — validação | smoke test + sessão do Claude Code | principal | utilizador com key, C |

O passo 1 (subscrição e key) é do utilizador e pode correr em paralelo com o lote A.

### 1.3 Critérios de "feito"

- O `claude` arranca via `claude-gw.ps1` e completa uma tarefa com edição de ficheiros.
- O `examples/agent_openai.py` responde através de `http://localhost:4000/v1`.
- Nenhuma key aparece no código; só no `.env`.

### 1.4 Riscos

- Tool calling dos modelos abertos inferior ao do Claude. Mitigar escolhendo o modelo com melhor score agêntico (ver 2.1).
- Limites de uso da subscrição Go. Ativar `max_parallel_requests` e um rate limit por key no LiteLLM.
- Tradução Anthropic↔OpenAI: thinking blocks, cache e imagens podem falhar. Testar cada um.

---

## Fase 2 — Escolha automática de modelo

**Objetivo:** cada pedido vai para o modelo certo (planear/orquestrar ou executar) sem o cliente escolher.

### 2.1 Pesquisa: melhor modelo para planear e para executar

**Método (repetir a cada ~2 meses, porque os modelos do Go mudam):**

1. **Inventário:** listar os modelos disponíveis no Go (`/models`), com contexto máximo, endpoint e custo relativo em quota.
2. **Benchmarks públicos**, por papel:

   | Papel | O que medir | Fontes |
   |---|---|---|
   | Planear/orquestrar | raciocínio longo, decomposição, uso de tools multi-step | SWE-bench Verified/Pro, Terminal-Bench, τ²-bench, Aider Polyglot (modo architect), Artificial Analysis Intelligence Index |
   | Executar | edição de código correta, rapidez, custo, tool calls válidos | Aider Polyglot (edit format %), LiveCodeBench, BFCL (function calling), Artificial Analysis (tokens/s, preço) |

   Outras fontes: OpenRouter rankings (uso real em coding agents), LMArena WebDev e a página de modelos do OpenCode.
3. **Eval próprio, que é o critério decisivo.** Criar `evals/` com 10–20 tarefas reais dos teus projetos, por exemplo:
   - planeamento: "desenha um plano para a feature X" (avaliado por rubrica);
   - execução: "aplica este diff", "corrige este teste" (avaliado por testes a passar).

   Correr cada modelo através do proxy (aliases temporários) e medir a taxa de sucesso, tool calls inválidos, latência p50/p95 e tokens gastos. Ferramenta sugerida: `promptfoo`, ou um script Python simples com logs do LiteLLM.
4. **Decisão:** registar num `MODELS.md` uma tabela com o vencedor por papel, um fallback e a data da avaliação.

### 2.2 Routing

Fazer uma progressão por camadas, da mais simples para a mais inteligente:

1. **Estático por alias.** O cliente pede `planner` ou `executor`. Isto já funciona depois da Fase 1.
2. **Regras.** Um hook `async_pre_call_hook` do LiteLLM (`router_hook.py`) escolhe o modelo por heurística: tamanho do contexto, presença de tools, palavras como "plan"/"design" vs "edit"/"fix", e se o pedido vem do subagente do Claude Code.
3. **Classificador com o Jev (TypeSafe AI).** Ver 2.3.
4. **Fallbacks.** Usar `fallbacks` e `context_window_fallbacks` do LiteLLM. Se um modelo falhar ou estourar o contexto, o pedido passa para o seguinte.

### 2.3 Integração do Jev (TypeSafe AI)

**O que é:** um "decision model" (System One). Não gera texto. Recebe um estado (texto/JSON) mais perguntas tipadas e devolve valores estruturados com probabilidades. É barato e tem latência baixa, por isso serve bem como **router**, não como modelo de resposta.

**Acesso:** early access em `console.typesafe.ai`. Endpoint `POST https://api.typesafe.ai/v1/systemone`, modelo `jev-latest`, SDKs em pip e npm. Também está listado no Cloudflare Workers AI e no Vercel AI Gateway.

**Uso planeado:**

1. Dentro do `router_hook.py`, enviar ao Jev um resumo do pedido: última mensagem do user, nº de tools, tamanho do contexto e system prompt truncado.
2. Fazer perguntas tipadas, por exemplo:
   - `task_type: enum[plan, orchestrate, execute, trivial]`
   - `complexity: enum[low, medium, high]`
   - `needs_long_context: bool`
3. Mapear para um alias. Por exemplo: `plan|orchestrate` ou `high` vai para `planner`; `execute` vai para `executor`; `trivial` vai para `fast`.
4. Se a confiança for menor que um limiar (p.ex. 0.7), ou se o Jev falhar ou passar de 300 ms, usar as regras da camada 2. O Jev nunca bloqueia um pedido.
5. Opcional: usar o Jev como **verificador** de outputs do executor (p.ex. "o diff resolve o pedido? bool") para decidir um retry com o `planner`.

**A validar antes de integrar:**
- Formato exato do request/response e os preços na doc oficial (as fontes divergem em detalhes).
- Latência real a partir de Portugal.
- Privacidade: o Jev recebe excertos de código. Mandar só resumos, e nunca secrets nem `.env`.
- Maturidade: o produto é recente (lançado em set/2026) e não tem certificações de compliance. Usar só em projetos pessoais.

**Medir:** comparar o routing com Jev, só regras e só estático no eval da 2.1 (sucesso, custo, latência).

### 2.3.1 Paralelização da Fase 2

| Lote | Subagents em paralelo | Modelo | Depende de |
|---|---|---|---|
| E — pesquisa | (a) benchmarks para planear/orquestrar · (b) benchmarks para executar · (c) doc oficial do Jev (API, preços, latência, privacidade) · (d) inventário dos modelos Go | haiku (d), sonnet (a–c) | Fase 1 |
| F — eval | (a) escrever as tarefas de `evals/` · (b) script runner + métricas | sonnet | E |
| G — correr eval | 1 subagent por modelo candidato, todos através do proxy | haiku | F |
| H — routing | (a) `router_hook.py` com regras · (b) cliente do Jev + fallback | sonnet | E(c), G |
| I — decisão | juntar resultados, escrever `MODELS.md`, escolher o routing | principal | G, H |

O lote G respeita os limites da subscrição Go: limitar a concorrência para não esgotar a quota.

### 2.4 Critérios de "feito"

- O Claude Code com `ANTHROPIC_MODEL=auto` funciona, e os logs mostram o modelo escolhido por pedido.
- O routing automático tem uma taxa de sucesso no eval igual ou melhor que o alias fixo, com menos quota gasta.
- O fallback funciona com o Jev desligado.

---

## Próximo passo

Executar a Fase 1, passos 1–3 (key, base URL e endpoints por modelo). Tudo o resto depende disto.
