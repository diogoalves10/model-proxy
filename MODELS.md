# Política de modelos — OpenCode Go

Revisão: **2026-12-09**. Rever de 2 em 2 meses ou quando o Go mudar a lista de modelos.

## Como o Go conta o uso

- A quota é **em dólares**, não em pedidos: cada pedido custa (tokens × preço por 1M do modelo). A resposta traz o custo em `opencode.allowance`, e `GET https://opencode.ai/inference/go/v1/usage` mostra a percentagem gasta.
- Limites: janela de 5 h = 20% do mês; semana = 50% (recomeça segunda 00:00 UTC); mês = 100%. Todos os modelos partilham a mesma quota.
- Desconto de cache: a doc só o publica para modelos de decisão. Para modelos de chat não está confirmado.

**Consequência:** o que gasta quota é **preço por token × tokens gerados**. Um modelo forte mas verboso pode sair mais caro por tarefa do que um modelo caro mas conciso.

## Níveis (aliases do proxy)

| Alias | Alias Claude Code | Modelo Go | Para quê | Custo/tarefa AA |
|---|---|---|---|---|
| `planner` | `claude-opus-5-5` | `kimi-k3.1-pro` | planear, orquestrar, rever planos, bugs difíceis | $3.68 |
| `executor` | `claude-sonnet-5-5` | `minimax-m4` | editar código, corrigir testes, tool calls | $1.74 |
| `fast` | `claude-haiku-5-5` | `deepseek-v4.1-flash` | subagents, pesquisa no código, tarefas simples | $0.60 |
| `trivial` | — | `gpt-6-luna` | títulos, resumos, classificar, commit messages | $0.15 |

Fallbacks (se o principal falhar): `planner`→`glm-5.4`, `executor`→`step-5`, `fast`→`minimax-m3.1-flash`.

### Provider extra: Meta Model API

| Alias | Modelo | Provider | Notas |
|---|---|---|---|
| `muse-ember` | `muse-ember-1.1` | Meta Model API (`https://api.meta.ai/v1`) | **Grátis até 2026-12-15 23:59 PT**; depois $0.07 / $0.35 por 1M. 150 RPM e 3M TPM por equipa. Contexto 1M, tool calling. |

- Não gasta quota do Go. Precisa de `META_MODEL_API_KEY` no `.env` (dev.meta.ai → API keys).
- Fora dos fallbacks dos níveis de propósito: é temporário e não foi testado com as tarefas da Fase 2.
- Alternativa: OpenRouter `meta/muse-ember-1.1:free` (20 pedidos/min, 50/dia sem créditos).
- Depois de 2026-12-15: decidir se fica (é barato) ou sai do `config.yaml`.

### Porquê estes

| Modelo | AA Index | Terminal-Bench 4.1 | Tokens/tarefa | $ in/out por 1M |
|---|---|---|---|---|
| kimi-k3.1-pro | 47 | 68.2% | 72k | 2 / 10 |
| minimax-m4 | 47 | 56.1% | 149k | 0.80 / 3.10 |
| glm-5.4 | 42 | 46.5% | 79k | n/d ($5.08/tarefa) |
| step-5 | 40 | 44.4% | 53k | n/d ($1.48/tarefa) |
| deepseek-v4.1-flash | 32 | 28–38% | n/d | 0.30 / 1.20 |
| gpt-6-luna | 28 | 12.6–15.2% | 75k | 0.10 / 0.50 |

- **Kimi vs GLM:** o Kimi K3 original (o que estava antes no `planner`) é fraco e está descontinuado (AA 17, TB 23%), e o GLM-5.4 era melhor do que ele. Mas o **Kimi K3.1 Pro** supera o GLM-5.4 no índice (47 vs 42), no Terminal-Bench (68% vs 46%) e no AutomationBench (73 vs 69), e gasta menos por tarefa ($3.68 vs $5.08).
- **qwen3.8-max** (antigo `executor`): sem dados no AA, e um único Terminal-Bench de 27%. Substituído.
- **claude-haiku-5-5** (antigo `fast`): muito verboso (226k tokens/tarefa) e fraco em tarefas agênticas. Substituído.

## Regras para poupar quota

1. **Por defeito usa `executor`.** O `planner` é só para planear ou quando o `executor` falha duas vezes.
2. **Subagents e tarefas de fundo usam sempre `fast` ou `trivial`.** Nunca `planner`.
3. **Cliente:** o OpenCode CLI é o mais leve (cerca de 24 mil caracteres de system prompt e tools, contra 78 mil no Claude Code). O Claude Code via proxy é o mais pesado: usa-o só quando precisares dele.
4. **Copilot BYOK:** as sugestões inline, o next-edit e a pesquisa semântica correm no Copilot e não gastam quota do Go. Deixa `chat.utilityModel` e `chat.utilitySmallModel` vazios, para os títulos e commits ficarem no Copilot.
5. **Sessões curtas.** Compacta o contexto cedo, porque cada passo reenvia o contexto inteiro.
6. **Não usar** (custo alto para o que dão): `gemini-4-argon` ($7.06/tarefa), `grok-4.7` ($7.77), `kimi-k3` (descontinuado), `deepseek-v4-pro` (AA 23), `claude-haiku-5-5`, `mimo-v2.6-flash` (59 min/tarefa), `minimax-m3` (devolve `<think>` como texto).
7. **Allowlist:** o proxy só serve os modelos que estão no `config.yaml`. Um modelo que não esteja lá não pode ser usado através dele.

## Aplicar a política por cliente

- **Proxy (agentes próprios, Copilot, Claude Code):** já aplicada no `config.yaml`. Reinicia o proxy depois de mudar.
- **Claude Code:** `claude --settings <repo>\clients\claude-code\settings-opencode.json`. O modelo por defeito é `claude-sonnet-5-5` (= `executor`) e os subagents usam `claude-haiku-5-5` (= `fast`).
- **OpenCode CLI:** copia `clients\opencode\opencode.json` para a raiz do projeto, ou para `~/.config/opencode/opencode.json` se a quiseres global. O `model` e o `small_model` aplicam os níveis, e o agente `plan` usa o `planner`. Confirma o prefixo `opencode-go/` com `opencode models` (pode ser outro).
- **Copilot (VS Code):** Custom Endpoint `http://127.0.0.1:4000/v1` com os modelos `executor`, `fast` e `planner`. Escolhe o `executor` no chat e deixa os utility models vazios.

## Incertezas

- Não há dados de Aider, SWE-bench Verified, LiveCodeBench nem BFCL para estes modelos. Os rankings vêm do Artificial Analysis e do Terminal-Bench.
- No AA, `deepseek-v4.1-flash` aparece como "V4.1 Flash 1017". Pode não ser exatamente a mesma versão do Go.
- O Go pode pesar os modelos de forma diferente da lista de preços do AA. Confirmar na Console Go.
- Validar com tarefas tuas (eval da Fase 2 no `docs/history/PLAN.md`) antes de fixar.

## Fontes

- Artificial Analysis: https://artificialanalysis.ai/leaderboards/models e as páginas `/models/kimi-k3-1-pro`, `/glm-5-4`, `/minimax-m4`, `/qwen4-max`, `/gemini-4-argon`, `/claude-haiku-5-5`, `/step-5`, `/kimi-k3`, `/deepseek-v4-pro`
- Terminal-Bench: https://benchlm.ai/benchmarks/terminal-bench
- OpenCode Go: https://opencode.ai/docs/en/go/ e https://opencode.ai/docs/console/go/
- Tokens por cliente: https://dev.to/larsderidder/five-clis-walk-into-a-context-window-1c5a e https://code.visualstudio.com/blogs/2026/06/17/improving-token-efficiency-in-github-copilot
- Copilot BYOK: https://code.visualstudio.com/docs/agent-customization/model-providers
- Meta Model API: https://dev.meta.ai/docs/pricing-rate-limits e https://dev.meta.ai/docs/muse-ember

## DeepSeek fora da hora de ponta (2026-12-10)

O Go cobra o DeepSeek V4.1 Flash a dobrar nos dias úteis, em UTC, das 01:00 às 04:00 e das 06:00 às 10:00. Fora dessas horas, o `executor` (e o `claude-sonnet-5-5`) passa a usar o DeepSeek primeiro, com Step 5 e MiniMax M4 como reserva. Na hora de ponta fica a ordem normal do perfil.

- Configuração: bloco `offpeak` em `profiles.yaml`.
- Lógica: `routing.py` (janela de ponta e escolha do grupo); o hook `opencode_session.py` troca `executor` por `executor@offpeak` em cada pedido, sem reiniciar o proxy.
- O `build_config.py` gera os grupos `@offpeak` no `config.yaml` e o `routing.json` que o hook lê.
- Ver o que está a ser usado agora e porquê: `.\scripts\switch.ps1 -Show`.
- No log do proxy aparece `[routing] executor -> executor@offpeak` sempre que a troca acontece.

Também nesta data, a partir do relatório `docs/research/opencode-go-models/report.md` (validado contra o endpoint Go): executor `[step-5, minimax-m4]` (quota $60 contra $15) e `hy4-flash` no trivial (o mais barato do catálogo, $0.07/$0.281, quota $100).

## Tools enviadas por cada cliente (2026-12-10)

O proxy regista no log quais as tools que o cliente (Claude Code, OpenCode, etc.) enviou para cada modelo. Serve para ver, em tempo real, o que cada cliente põe à disposição do modelo em cada pedido — tanto em `/v1/chat/completions` (formato OpenAI) como em `/v1/messages` (formato Anthropic), com os nomes já traduzidos para uma lista única.

- A linha aparece no `logs/proxy.log` uma vez por sessão e modelo e só volta a aparecer quando o conjunto de tools muda; repetir o mesmo pedido não gera ruído.
- Formato: `[tools] executor (3): Read, Edit, Bash`. Com zero tools é `[tools] executor (0): sem tools`.
- O modelo é o alias como o cliente o pediu; quando há troca fora da hora de ponta aparece a seguir: `[tools] executor -> executor@offpeak (3): ...`.
- Com mais de 40 tools a lista é cortada e a linha acaba em `..., (+N more)`, com o total entre parêntesis a contar todas.
- Lógica: `tools_log.py` (extrai e formata os nomes, sem LiteLLM); o hook `opencode_session.py` só imprime a linha quando o conjunto muda.
- Ver as últimas linhas: `Select-String -Path .\logs\proxy.log -Pattern '\[tools\]' | Select-Object -Last 20`
- Ver em direto: `Get-Content .\logs\proxy.log -Wait | Select-String '\[tools\]'`
