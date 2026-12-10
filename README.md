# model-proxy

## O que é

Proxy LiteLLM local sobre a subscrição OpenCode Go. Expõe `/v1/messages` (formato Anthropic) para o Claude Code e `/v1/chat/completions` (formato OpenAI) para agentes próprios.
Os clientes usam os aliases `planner`, `executor` e `fast`. Para o Claude Code há aliases com nomes Anthropic: `claude-opus-5-5` (= `planner` = kimi-k3), `claude-sonnet-5-5` (= `executor` = qwen3.8-max), `claude-haiku-5-5` (= `fast` = Haiku 5.5 real). Mapa em `config.yaml`.

## Estrutura

| Pasta / ficheiro | O que é |
|---|---|
| `profiles.yaml` | fonte de verdade: modelos, aliases e perfis |
| `scripts/build_config.py` | gera `config.yaml` e `routing.json` (ambos fora do git) |
| `opencode_session.py`, `routing.py`, `tools_log.py` | hook do proxy: header de sessão, troca fora da ponta, log de tools |
| `scripts/` | arrancar, trocar de perfil, smoke test, quota, autostart, `claude-gw.ps1` |
| `tests/` | `.venv\Scripts\python -m unittest discover -s tests` |
| `clients/claude-code/` | settings do Claude Code; copia `settings-opencode.example.json` para `settings-opencode.json` e põe a master key |
| `clients/opencode/` | config do OpenCode CLI direto ao Go |
| `examples/` | agente mínimo com tool calling através do proxy |
| `MODELS.md` | política de modelos em vigor |
| `docs/research/` | pesquisa e benchmarks que suportam o `MODELS.md` |
| `docs/history/` | plano inicial e resumo de 2026-12-09 |

## Estado (2026-12-09): funcional

- `scripts\smoke-test.ps1`: 6/6 testes passam (chat, messages, tool use, streaming).
- Claude Code sem interface, via proxy: leu e escreveu ficheiros corretamente.
- `~/.claude\settings.json` tem o bloco `env` a apontar para o proxy: o `claude` arranca direto com os modelos do Go, sem scripts.
- Alternância testada: ver "Alternar para a subscrição Anthropic".

## Trocar de modelo

**Global (todos os clientes de uma vez): perfis.** A fonte é o `profiles.yaml`. O `config.yaml` é gerado a partir dele: não o edites à mão.

```powershell
.\scripts\switch.ps1 auto     # Ember até 2026-12-15, depois Go (sozinho, a cada arranque)
.\scripts\switch.ps1 ember    # Muse Ember por defeito, Go como fallback
.\scripts\switch.ps1 go       # só OpenCode Go
.\scripts\switch.ps1          # regenera depois de editares profiles.yaml
.\scripts\switch.ps1 -Show    # mostra o perfil ativo
```

O switch regenera o `config.yaml` e reinicia o proxy em cerca de 20 s. Os clientes não mudam nada, porque continuam a pedir `planner`, `executor`, `fast` ou `trivial`.

**Pontual (um pedido): pelo nome exato.** Todos os modelos do catálogo também estão disponíveis pelo nome: `model="kimi-k3.1-pro"`, `model="muse-ember"`, `model="minimax-m4"`, etc. Serve para os teus agentes, para o seletor do Copilot e para `/model` no Claude Code.

**Por subscrição:**

| Quero usar | Como |
|---|---|
| Anthropic | `claude` (por defeito, sem proxy) |
| Proxy (Ember/Go) no Claude Code | `claude --settings <repo>\clients\claude-code\settings-opencode.json` |
| Go no VS Code | painel OpenCode (extensão própria), seletor de modelo no topo |
| Proxy nos agentes ou no Copilot | `base_url http://127.0.0.1:4000/v1` + alias |

**Quota do Go:** `.\scripts\usage.ps1` mostra a janela de 5 h, a semana e o mês. Não gasta quota.

## Operação diária

- **Arranque automático do proxy no login:** corre uma vez `.\scripts\install-autostart.ps1` (tarefa agendada `model-proxy`, escondida, log em `logs\proxy.log`). Remover: `-Uninstall`. Sem isto o proxy só corre se fizeres `.\scripts\start.ps1`.
- **Smoke test:** `.\scripts\smoke-test.ps1` (com `-Upstream` lista os modelos reais do Go).
- **Claude Code:** abre o `claude` normalmente.
- **Nunca expor a porta 4000 à internet.**

## Alternar para a subscrição Anthropic

**Numa sessão pontual**, sem mexer no settings global:

```powershell
claude --settings <repo>\clients\claude-code\settings-anthropic.json
```

Esse ficheiro repõe `ANTHROPIC_BASE_URL=https://api.anthropic.com` e esvazia `ANTHROPIC_AUTH_TOKEN` e os `*_MODEL`, ficando o login claude.ai e os modelos Anthropic reais.

**De forma permanente:** edita `~/.claude\settings.json` e apaga as variáveis do bloco `env` sem prefixo `ANTERIOR_` (ou o bloco `env` inteiro). As variáveis `ANTERIOR_*` guardam os valores anteriores e não têm efeito. Backup do ficheiro antes da mudança: `settings.json.bak-2026-12-09`.

**Importante:** o `settings.json` do Claude Code tem de ser JSON estrito. Comentários `//` ou `/* */` fazem-no falhar o carregamento ("Invalid or malformed JSON") e o CLI segue sem os settings.

## GitHub Copilot no VS Code

Provider **Custom Endpoint**: `Chat: Manage Language Models` → Add provider → Custom Endpoint.
- Base URL: `http://127.0.0.1:4000/v1`
- Key: `LITELLM_MASTER_KEY`
- Modelos: `planner`, `executor`, `fast` (ou os nomes Anthropic)
- Tipo de API: Chat Completions (também aceita Anthropic Messages)

Funciona no chat e no agent mode; as sugestões inline continuam na subscrição do Copilot.

## Primeiro arranque (setup do zero)

1. Copia `.env.example` para `.env`.
2. Preenche `OPENCODE_API_KEY` e gera a `LITELLM_MASTER_KEY` com o comando que está no `.env.example`.
3. Arranca e valida, por esta ordem:
   - (a) Num terminal: `.\scripts\start.ps1` (cria a venv e instala dependências na 1ª vez).
   - (b) Noutro terminal: `.\scripts\smoke-test.ps1 -Upstream` (mostra os ids reais do Go e testa o proxy).
   - (c) Se algum id estiver errado, ajusta o `profiles.yaml` e reinicia o `start.ps1` (o `config.yaml` é gerado).
   - (d) `.\scripts\claude-gw.ps1` abre o Claude Code através do proxy (alternativa ao settings global).

Se o PowerShell bloquear os scripts:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

## Usar com agentes próprios

- `base_url`: `http://127.0.0.1:4000/v1`
- `api_key`: o valor de `LITELLM_MASTER_KEY`
- `model`: um alias (`planner`, `executor` ou `fast`)

SDK OpenAI:

```python
import os
from openai import OpenAI

client = OpenAI(
    base_url="http://127.0.0.1:4000/v1",
    api_key=os.environ["LITELLM_MASTER_KEY"],
)
r = client.chat.completions.create(
    model="executor",
    messages=[{"role": "user", "content": "Olá"}],
)
print(r.choices[0].message.content)
```

SDK Anthropic (sem `/v1` no `base_url`):

```python
import os
from anthropic import Anthropic

client = Anthropic(
    base_url="http://127.0.0.1:4000",
    api_key=os.environ["LITELLM_MASTER_KEY"],
)
r = client.messages.create(
    model="planner",
    max_tokens=256,
    messages=[{"role": "user", "content": "Olá"}],
)
print(r.content[0].text)
```

Exemplo completo com tool calling: `examples/agent_openai.py`.

## Variáveis que o claude-gw.ps1 define

Só no âmbito do processo; não toca em ficheiros de definições.

| Variável | Valor |
|---|---|
| `ANTHROPIC_BASE_URL` | `http://127.0.0.1:4000` |
| `ANTHROPIC_AUTH_TOKEN` | `LITELLM_MASTER_KEY` |
| `ANTHROPIC_MODEL` | `planner` |
| `ANTHROPIC_DEFAULT_OPUS_MODEL` | `planner` |
| `ANTHROPIC_DEFAULT_SONNET_MODEL` | `executor` |
| `ANTHROPIC_DEFAULT_HAIKU_MODEL` | `fast` |
| `CLAUDE_CODE_SUBAGENT_MODEL` | `executor` |
| `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` | `1` |
| `CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS` | `1` |

Remove também `ANTHROPIC_API_KEY` e `OPENCODE_API_KEY` do processo. Um bloco `env` em `~/.claude/settings.json` sobrepõe-se a estas variáveis; verifica com `/status`.

## Limitações conhecidas

- A Anthropic não suporta oficialmente o Claude Code com modelos não-Claude: tool calls, thinking e streaming podem falhar.
- Nomes de alias personalizados podem falhar a validação de modelos do Claude Code. Se falhar, renomeia os aliases no `config.yaml` para ids tipo Claude.
- Virtual keys por cliente exigem Postgres. O MVP usa só a master key.
- O OpenCode Go pede um user agent próprio e um header `x-opencode-session` estável por conversa. Ainda não implementado (Fase 2 / hook).
- Os limites da quota Go são partilhados (mensal; janela de 5h = 20%, semanal = 50%). O limite de concorrência não está documentado.
- O proxy escuta só em `127.0.0.1`. Nunca o expor à internet.

## Próximos passos

Ver a Fase 2 em [docs/history/PLAN.md](docs/history/PLAN.md#fase-2--escolha-automática-de-modelo).
