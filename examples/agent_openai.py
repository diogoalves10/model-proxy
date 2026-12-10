"""Agente mínimo com tool calling através do gateway LiteLLM.

Como correr (PowerShell):

    $env:LITELLM_MASTER_KEY = "..."
    python examples/agent_openai.py "pergunta"

Variáveis de ambiente:
    LLM_GATEWAY_URL     (omissão: http://127.0.0.1:4000/v1)
    LITELLM_MASTER_KEY  (obrigatória)
    LLM_MODEL           (omissão: executor; alternativas: planner, fast)

Nota: qualquer SDK compatível com OpenAI funciona com o gateway,
bastando mudar o base_url e a api_key.

Dependência única: pip install openai
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from openai import OpenAI

DEFAULT_PROMPT = "Lê o docs/history/PLAN.md e resume a Fase 1 em 3 linhas."
MAX_ITERATIONS = 8
MAX_FILE_BYTES = 20 * 1024  # 20 KB

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Lê um ficheiro de texto da pasta de trabalho atual (máx. 20 KB).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Caminho relativo do ficheiro."}
                },
                "required": ["path"],
            },
        },
    }
]


def read_file(path: str) -> str:
    """Lê um ficheiro de texto dentro do CWD; devolve erro em texto se falhar."""
    root = Path.cwd().resolve()
    target = (root / path).resolve()
    # Impede acesso fora da pasta de trabalho
    if not target.is_relative_to(root):
        return "Erro: caminho fora da pasta de trabalho."
    if not target.is_file():
        return f"Erro: ficheiro não encontrado: {path}"
    if target.stat().st_size > MAX_FILE_BYTES:
        return f"Erro: ficheiro excede {MAX_FILE_BYTES} bytes."
    try:
        return target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return f"Erro ao ler ficheiro: {exc}"


def run_tool(name: str, arguments: str) -> str:
    """Executa a ferramenta pedida pelo modelo."""
    if name != "read_file":
        return f"Erro: ferramenta desconhecida: {name}"
    try:
        args = json.loads(arguments or "{}")
        return read_file(str(args["path"]))
    except (json.JSONDecodeError, KeyError) as exc:
        return f"Erro: argumentos inválidos: {exc}"


def run_agent(client: OpenAI, model: str, prompt: str) -> str:
    """Ciclo do agente: chama o modelo, executa tools, repete até terminar."""
    messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
    for _ in range(MAX_ITERATIONS):
        response = client.chat.completions.create(
            model=model, messages=messages, tools=TOOLS
        )
        msg = response.choices[0].message
        messages.append(msg.model_dump(exclude_none=True))
        if not msg.tool_calls:
            return msg.content or ""
        for call in msg.tool_calls:
            print(f"[tool] {call.function.name}({call.function.arguments})", file=sys.stderr)
            result = run_tool(call.function.name, call.function.arguments)
            messages.append(
                {"role": "tool", "tool_call_id": call.id, "content": result}
            )
    return f"Limite de {MAX_ITERATIONS} iterações atingido sem resposta final."


def main() -> None:
    """Lê configuração do ambiente, corre o agente e imprime a resposta."""
    api_key = os.environ.get("LITELLM_MASTER_KEY")
    if not api_key:
        sys.exit("Erro: define LITELLM_MASTER_KEY (ex.: $env:LITELLM_MASTER_KEY = \"...\").")
    base_url = os.environ.get("LLM_GATEWAY_URL", "http://127.0.0.1:4000/v1")
    model = os.environ.get("LLM_MODEL", "executor")
    prompt = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PROMPT

    client = OpenAI(base_url=base_url, api_key=api_key)
    print(run_agent(client, model, prompt))


if __name__ == "__main__":
    main()
