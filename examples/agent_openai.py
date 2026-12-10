"""Minimal tool-calling agent through the LiteLLM gateway.

How to run (PowerShell):

    $env:LITELLM_MASTER_KEY = "..."
    python examples/agent_openai.py "question"

Environment variables:
    LLM_GATEWAY_URL     (default: http://127.0.0.1:4000/v1)
    LITELLM_MASTER_KEY  (required)
    LLM_MODEL           (default: executor; alternatives: planner, fast)

Note: any OpenAI-compatible SDK works with the gateway;
just change base_url and api_key.

Only dependency: pip install openai
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from openai import OpenAI

DEFAULT_PROMPT = "Read docs/history/PLAN.md and summarise Phase 1 in 3 lines."
MAX_ITERATIONS = 8
MAX_FILE_BYTES = 20 * 1024  # 20 KB

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Reads a text file from the current working folder (max. 20 KB).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative path of the file."}
                },
                "required": ["path"],
            },
        },
    }
]


def read_file(path: str) -> str:
    """Reads a text file inside the CWD; returns the error as text on failure."""
    root = Path.cwd().resolve()
    target = (root / path).resolve()
    # Blocks access outside the working folder
    if not target.is_relative_to(root):
        return "Error: path outside the working folder."
    if not target.is_file():
        return f"Error: file not found: {path}"
    if target.stat().st_size > MAX_FILE_BYTES:
        return f"Error: file exceeds {MAX_FILE_BYTES} bytes."
    try:
        return target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return f"Error reading file: {exc}"


def run_tool(name: str, arguments: str) -> str:
    """Runs the tool requested by the model."""
    if name != "read_file":
        return f"Error: unknown tool: {name}"
    try:
        args = json.loads(arguments or "{}")
        return read_file(str(args["path"]))
    except (json.JSONDecodeError, KeyError) as exc:
        return f"Error: invalid arguments: {exc}"


def run_agent(client: OpenAI, model: str, prompt: str) -> str:
    """Agent loop: calls the model, runs tools, repeats until done."""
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
    return f"Limit of {MAX_ITERATIONS} iterations reached without a final answer."


def main() -> None:
    """Reads configuration from the environment, runs the agent and prints the answer."""
    api_key = os.environ.get("LITELLM_MASTER_KEY")
    if not api_key:
        sys.exit("Error: set LITELLM_MASTER_KEY (e.g. $env:LITELLM_MASTER_KEY = \"...\").")
    base_url = os.environ.get("LLM_GATEWAY_URL", "http://127.0.0.1:4000/v1")
    model = os.environ.get("LLM_MODEL", "executor")
    prompt = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PROMPT

    client = OpenAI(base_url=base_url, api_key=api_key)
    print(run_agent(client, model, prompt))


if __name__ == "__main__":
    main()
