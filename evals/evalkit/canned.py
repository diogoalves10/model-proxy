"""Fake chat client for --dry-run (no network, no key, fixed numbers).

The runner sets ``client.current_task_id`` before each attempt and
before each judge call; the client answers from that task's solution/
or start/ files. This is the ONLY client allowed to read solution/
content. Responses are ``client.ChatResponse`` like the real client's:
the runner treats every client the same way.

Model names: "canned-right" (solution), "canned-wrong" (start / bad
plan / no-write tools run), "canned-flaky" (behaves like canned-right
but its first call per session fails with a simulated 429 and is
retried internally, reporting ``retry_count=1`` like the real client
does), "canned-judge" (scores the answer plan in the last user
message). Any other name raises ValueError; refusing real model names
under --dry-run is the runner's job.

Tools state machine (kind=tools, per session, counting only calls
that succeeded): canned-right/flaky emit list_files, then
read_file(answer_file or first start file), then write_file for each
solution file that differs from start (all solution files when none
differ), then a final text reply. canned-wrong emits list_files then
a final text (workspace unchanged).

Judge: canned-judge scans the last user message for plan-shaped JSON
objects (dicts with a "steps" list), takes the last one as the answer,
and compares it for equality with the reference plan (solution/
plan.json) of the current task. Equal -> every rubric id met=true,
otherwise met=false.
"""
from __future__ import annotations

import json
import re

from .client import ChatResponse
from .tasks import TaskSpec, load_solution_files, to_view

__all__ = ["CannedClient", "Transient429"]

# Fixed canned numbers: latency/tokens/cost are constant per spec.
LATENCY_S = 0.01
PROMPT_TOKENS = 100
COMPLETION_TOKENS = 50
COST = 0.001

KNOWN_MODELS = frozenset({"canned-right", "canned-wrong", "canned-flaky", "canned-judge"})


class Transient429(Exception):
    """Simulated HTTP 429 on canned-flaky's first call per session.

    Kept only for the public name; the flaky retry happens inside
    CannedClient itself, so the runner needs no special case.
    """

    retry_after = 0.0


def _last_user_text(messages) -> str:
    """Text of the last user message (str content or text parts joined)."""
    fallback = ""
    for msg in reversed(list(messages)):
        if isinstance(msg, dict):
            role, content = msg.get("role"), msg.get("content")
        else:
            role = getattr(msg, "role", None)
            content = getattr(msg, "content", None)
        if isinstance(content, str) and content:
            fallback = content
        if role == "user":
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                parts = []
                for part in content:
                    if isinstance(part, dict) and isinstance(part.get("text"), str):
                        parts.append(part["text"])
                    elif isinstance(part, str):
                        parts.append(part)
                return "\n".join(parts)
            return ""
    return fallback


def _candidate_plans(text: str) -> list[dict]:
    """All top-level JSON objects with a "steps" list, in text order."""
    decoder = json.JSONDecoder()
    out: list[dict] = []
    for i, ch in enumerate(text):
        if ch != "{":
            continue
        try:
            obj, _end = decoder.raw_decode(text[i:])
        except ValueError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("steps"), list):
            out.append(obj)
    return out


def _fenced_python(content: str) -> str:
    body = content if content.endswith("\n") or content == "" else content + "\n"
    return f"```python\n{body}```"


class CannedClient:
    """Deterministic fake client. See module docstring."""

    def __init__(self, tasks_by_id) -> None:
        if isinstance(tasks_by_id, dict):
            self.tasks_by_id: dict[str, TaskSpec] = dict(tasks_by_id)
        else:  # iterable of TaskSpec
            self.tasks_by_id = {t.id: t for t in tasks_by_id}
        self.current_task_id: str | None = None
        self.calls = 0  # total successful complete() invocations
        self._flaky_seen: set[str] = set()
        self._tool_step: dict[str, int] = {}
        self._start_cache: dict[str, dict[str, str]] = {}
        self._solution_cache: dict[str, dict[str, str]] = {}
        self._call_seq = 0

    # -- task data -----------------------------------------------------

    def _spec(self) -> TaskSpec:
        if not self.current_task_id:
            raise ValueError(
                "CannedClient: current_task_id is not set "
                "(the runner must set it before each attempt)"
            )
        spec = self.tasks_by_id.get(self.current_task_id)
        if spec is None:
            raise ValueError(
                f"CannedClient: unknown current task {self.current_task_id!r}"
            )
        return spec

    def _start_files(self, spec: TaskSpec) -> dict[str, str]:
        if spec.id not in self._start_cache:
            try:
                self._start_cache[spec.id] = dict(to_view(spec).start_files)
            except Exception:
                self._start_cache[spec.id] = {}
        return self._start_cache[spec.id]

    def _solution_files(self, spec: TaskSpec) -> dict[str, str]:
        if spec.id not in self._solution_cache:
            self._solution_cache[spec.id] = load_solution_files(spec)
        return self._solution_cache[spec.id]

    # -- response helpers ----------------------------------------------

    def _response(self, model: str, content: str = "", tool_calls=None, retry_count: int = 0):
        calls = list(tool_calls or [])
        return ChatResponse(
            content=content,
            tool_calls=calls,
            prompt_tokens=PROMPT_TOKENS,
            completion_tokens=COMPLETION_TOKENS,
            latency_s=LATENCY_S,
            cost=COST,
            cost_unknown=False,
            served_model=model,
            finish_reason="tool_calls" if calls else "stop",
            retry_count=retry_count,
            retry_wait_s=0.0,
            model_requested=model,
        )

    def _tool_call(self, name: str, args: dict) -> dict:
        # Flat shape of client.ChatResponse.tool_calls entries:
        # {"id", "name", "arguments": JSON str}.
        self._call_seq += 1
        return {
            "id": f"canned-{self._call_seq}",
            "name": name,
            "arguments": json.dumps(args),
        }

    # -- per-kind answers ----------------------------------------------

    def _code_answer(self, spec: TaskSpec, right: bool) -> str:
        answer_file = spec.answer_file
        if right:
            files = self._solution_files(spec)
            if answer_file and answer_file in files:
                return _fenced_python(files[answer_file])
            if files:
                return _fenced_python(files[sorted(files)[0]])
            raise ValueError(f"CannedClient: task '{spec.id}' has no solution files")
        start = self._start_files(spec)
        if answer_file and answer_file in start:
            return _fenced_python(start[answer_file])
        # Absent answer file: a syntactically valid stub that cannot pass.
        return "```python\npass\n```"

    def _plan_answer(self, spec: TaskSpec, right: bool) -> str:
        files = self._solution_files(spec)
        name = "plan.json" if right else "bad_plan.json"
        if name not in files:
            raise ValueError(
                f"CannedClient: task '{spec.id}' solution/{name} is missing"
            )
        return files[name].strip()

    def _tools_step(self, spec: TaskSpec, model: str, session: str, right: bool):
        """Advance the per-session tools state machine by one step."""
        step = self._tool_step.get(session, 0)
        self._tool_step[session] = step + 1

        if step == 0:
            return self._response(
                model, tool_calls=[self._tool_call("list_files", {})]
            )
        if not right:
            return self._response(model, content="done (no changes)")

        start = self._start_files(spec)
        solution = {
            rel: text
            for rel, text in sorted(self._solution_files(spec).items())
            if start.get(rel) != text
        }
        if not solution:
            solution = dict(sorted(self._solution_files(spec).items()))

        if step == 1:
            target = spec.answer_file
            if not (target and target in start):
                target = sorted(start)[0] if start else sorted(solution)[0]
            return self._response(
                model, tool_calls=[self._tool_call("read_file", {"path": target})]
            )
        write_index = step - 2
        paths = sorted(solution)
        if write_index < len(paths):
            rel = paths[write_index]
            return self._response(
                model,
                tool_calls=[
                    self._tool_call(
                        "write_file", {"path": rel, "content": solution[rel]}
                    )
                ],
            )
        return self._response(model, content="done")

    def _judge_answer(self, spec: TaskSpec, messages) -> str:
        text = _last_user_text(messages)
        rubric_ids = [
            str(item["id"])
            for item in spec.rubric
            if isinstance(item, dict) and "id" in item
        ]
        if not rubric_ids:
            rubric_ids = re.findall(r'"id"\s*:\s*"([^"]+)"', text)
        files = self._solution_files(spec)
        reference = None
        if "plan.json" in files:
            try:
                reference = json.loads(files["plan.json"])
            except ValueError:
                reference = None
        candidates = _candidate_plans(text)
        answer = candidates[-1] if candidates else None
        met = answer is not None and reference is not None and answer == reference
        scores = [
            {"id": rid, "met": met, "evidence": "canned"} for rid in rubric_ids
        ]
        return json.dumps({"scores": scores})

    # -- entry point ---------------------------------------------------

    def _answer_once(self, messages, model: str, session: str) -> ChatResponse:
        spec = self._spec()
        if model == "canned-judge":
            return self._response(model, content=self._judge_answer(spec, messages))

        right = model in ("canned-right", "canned-flaky")
        if spec.kind == "code":
            return self._response(model, content=self._code_answer(spec, right))
        if spec.kind == "plan":
            return self._response(model, content=self._plan_answer(spec, right))
        if spec.kind == "tools":
            return self._tools_step(spec, model, session, right)
        raise ValueError(f"CannedClient: task '{spec.id}' has unknown kind {spec.kind!r}")

    def complete(self, messages, model: str, tools=None, session_id: str = "", **_ignored):
        """Return a canned response for ``model`` (see module docstring).

        canned-flaky fails its first call per session with a simulated
        429 and retries internally, like the real client does; the
        successful response reports ``retry_count=1``.
        """
        if model not in KNOWN_MODELS:
            raise ValueError(f"CannedClient: unknown canned model {model!r}")

        session = session_id or f"{model}:{self.current_task_id or '?'}"
        retry_count = 0
        if model == "canned-flaky" and session not in self._flaky_seen:
            self._flaky_seen.add(session)
            retry_count = 1
            # Simulated first-try 429: nothing is produced on the
            # first try, so the tools state machine must NOT advance.
            # The retry below is the real (first successful) answer.

        response = self._answer_once(messages, model, session)
        if retry_count:
            response.retry_count = retry_count
        self.calls += 1
        return response
