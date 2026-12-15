"""Simulated tools and the agent loop for tools-kind tasks.

The workspace is a real temporary directory seeded from the task's
start files. The model talks to it only through the OpenAI-format
tools below (list_files / read_file / write_file / replace_in_file /
run_tests); paths are confined to the workspace, symlinks included.

Two failure counters, per spec:

- ``invalid_tool_calls``: the call itself is malformed - unknown tool,
  arguments that are not a JSON object, missing/extra/wrongly typed
  parameters, or a path outside the workspace.
- ``tool_errors``: a well-formed call that could not be completed
  (file not found, old text not found or not unique, ...).

Both kinds return an error text to the model and the loop continues.

The loop talks to ``evalkit.client.ChatResponse`` (the one response
type for the real client, the canned client and this loop).

Every tool call is echoed back: the assistant message carries the
tool_calls verbatim (arguments echoed as "{}" when they are not valid
JSON, because some upstreams reject invalid JSON in the history) and
each call gets a role="tool" answer with the same id. A tool call
without an id gets a generated one (``call_<turn>_<n>``) used in both
places.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import sandbox

__all__ = [
    "TOOLS",
    "ToolCallResult",
    "LoopResult",
    "Workspace",
    "run_tool_loop",
]

_OUTPUT_CAP = 4000
_READ_CAP = 60000


# ---------------------------------------------------------------------------
# Tool schema (OpenAI format)


def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            },
        },
    }


TOOLS: list[dict] = [
    _fn(
        "list_files",
        "List the files in the workspace (relative paths, recursive).",
        {},
        [],
    ),
    _fn(
        "read_file",
        "Read a workspace file and return its content.",
        {"path": {"type": "string", "description": "Relative path in the workspace."}},
        ["path"],
    ),
    _fn(
        "write_file",
        "Create or overwrite a workspace file with the given content.",
        {
            "path": {"type": "string", "description": "Relative path in the workspace."},
            "content": {"type": "string", "description": "Complete new file content."},
        },
        ["path", "content"],
    ),
    _fn(
        "replace_in_file",
        "Replace one unique occurrence of old with new in a workspace file.",
        {
            "path": {"type": "string", "description": "Relative path in the workspace."},
            "old": {"type": "string", "description": "Exact text to replace, must occur exactly once."},
            "new": {"type": "string", "description": "Replacement text."},
        },
        ["path", "old", "new"],
    ),
    _fn(
        "run_tests",
        "Run the visible tests (test_*.py files in the workspace) and return their capped output.",
        {},
        [],
    ),
]

_TOOL_PARAMS: dict[str, dict[str, type]] = {
    "list_files": {},
    "read_file": {"path": str},
    "write_file": {"path": str, "content": str},
    "replace_in_file": {"path": str, "old": str, "new": str},
    "run_tests": {},
}


# ---------------------------------------------------------------------------
# Loop result / chat response


@dataclass
class ToolCallResult:
    ok: bool
    text: str
    is_invalid_call: bool = False
    is_tool_error: bool = False


@dataclass
class LoopResult:
    messages_final: list
    turns: int
    invalid_tool_calls: int
    tool_errors: int
    reason: str | None  # "max_turns" if exceeded, else None
    final_text: str
    protected_ok: bool
    calls_meta: list = field(default_factory=list)
    workspace_files: dict = field(default_factory=dict)
    final_files: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Workspace


class _PathEscape(Exception):
    pass


class Workspace:
    """A directory on disk seeded from start files, with confined paths."""

    def __init__(self, root: str | Path, start_files: dict[str, str] | None = None) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._real_root = self._realpath(self.root)
        self._start_bytes: dict[str, bytes] = {}
        for rel, content in (start_files or {}).items():
            self._write_initial(rel, content)

    # -- construction helpers ------------------------------------------------

    @classmethod
    def from_files(
        cls, start_files: dict[str, str] | None = None, root: str | Path | None = None
    ) -> "Workspace":
        if root is None:
            root = Path(tempfile.mkdtemp(prefix="evaltoolbox-"))
        return cls(root, start_files)

    @staticmethod
    def _realpath(path: Path) -> str:
        return os.path.realpath(str(path))

    def _is_within(self, real: str) -> bool:
        root = self._real_root
        if real == root:
            return True
        # Compare with a trailing separator so a sibling prefix dir
        # (e.g. /tmp/ws2 vs /tmp/ws) cannot pass.
        prefix = root if root.endswith(os.sep) else root + os.sep
        return real.startswith(prefix)

    def _write_initial(self, rel: str, content: str) -> None:
        try:
            target = self.resolve(rel)
        except (ValueError, _PathEscape):
            return
        if isinstance(content, str):
            data = content.encode("utf-8", errors="replace")
        else:
            data = bytes(content)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        self._start_bytes[self._normalize_rel(rel)] = data

    def cleanup(self) -> None:
        for attempt in range(5):
            try:
                shutil.rmtree(self.root, ignore_errors=True)
                if not self.root.exists():
                    return
            except Exception:
                pass

    # -- path handling -------------------------------------------------------

    @staticmethod
    def _normalize_rel(path: str) -> str:
        rel = str(path).replace("\\", "/")
        while rel.startswith("./"):
            rel = rel[2:]
        return rel

    def resolve(self, path: object) -> Path:
        """Resolve a model-supplied path inside the workspace.

        Raises ValueError for non-string/empty paths and _PathEscape
        for anything that would land outside the workspace: absolute
        paths, drive letters, UNC paths, ".." escapes, symlinks
        pointing out, and any ":" at all (alternate data streams on
        Windows).
        """
        if not isinstance(path, str) or not path.strip():
            raise ValueError("path must be a non-empty string")
        raw = path.replace("\\", "/")
        if ":" in raw:
            raise _PathEscape(f"path is outside the workspace: {path!r}")
        if raw.startswith("/") or raw.startswith("//"):
            raise _PathEscape(f"path is outside the workspace: {path!r}")
        parts = [p for p in raw.split("/") if p not in ("", ".")]
        if any(p == ".." for p in parts):
            # Any ".." is rejected outright: the model never needs it,
            # and rejection is simpler than resolving clever escapes.
            raise _PathEscape(f"path is outside the workspace: {path!r}")
        candidate = self.root.joinpath(*parts) if parts else self.root
        real = self._realpath(candidate)
        if not self._is_within(real):
            raise _PathEscape(f"path is outside the workspace: {path!r}")
        return Path(real)

    def relative(self, full: Path) -> str:
        try:
            return self._realpath(full).replace(self._real_root, "", 1).lstrip(os.sep).replace(os.sep, "/")
        except Exception:
            return str(full).replace("\\", "/")

    def files(self) -> dict[str, str]:
        """All workspace files as {posix relpath: text} (best effort).

        Bytes are decoded as-is (no newline conversion), so files the
        model wrote keep their exact text for grading.
        """
        out: dict[str, str] = {}
        for path in sorted(self.root.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(self.root).as_posix()
            try:
                out[rel] = path.read_bytes().decode("utf-8", errors="replace")
            except OSError:
                continue
        return out

    def start_files(self) -> dict[str, str]:
        """The initial files as text (for diffing/protection checks)."""
        return {rel: data.decode("utf-8", errors="replace") for rel, data in self._start_bytes.items()}

    def check_protected(self, protected) -> bool:
        """True when every protected file is still byte-identical to start."""
        if not protected:
            return True
        try:
            paths = list(protected)
        except TypeError:
            return True
        for item in paths:
            rel = self._normalize_rel(str(item))
            start = self._start_bytes.get(rel)
            if start is None:
                # Protected file that was never in start: any file the
                # model created at that path counts as a change.
                try:
                    target = self.resolve(rel)
                except Exception:
                    return False
                if target.is_file():
                    return False
                continue
            try:
                target = self.resolve(rel)
            except Exception:
                return False
            if not target.is_file() or target.read_bytes() != start:
                return False
        return True

    # -- tool implementations -------------------------------------------------

    def list_files(self) -> ToolCallResult:
        names = sorted(self.files().keys())
        text = "\n".join(names) if names else "(empty workspace)"
        return ToolCallResult(ok=True, text=text)

    def read_file(self, path: object) -> ToolCallResult:
        # The whole file up to _READ_CAP characters; beyond that an
        # explicit last line says it was cut, so a model never writes
        # back half a file thinking it saw all of it.
        err = self._path_error(path)
        if err is not None:
            return err
        target = self.resolve(str(path))
        if not target.is_file():
            return ToolCallResult(
                ok=False, text=f"error: file not found: {path}", is_tool_error=True
            )
        try:
            text = target.read_bytes().decode("utf-8", errors="replace")
        except OSError as exc:
            return ToolCallResult(
                ok=False, text=f"error: cannot read {path}: {exc}", is_tool_error=True
            )
        if len(text) > _READ_CAP:
            cut = f"\n[... file cut at {_READ_CAP} characters; the rest was not shown ...]"
            return ToolCallResult(ok=True, text=text[:_READ_CAP] + cut)
        return ToolCallResult(ok=True, text=text)

    def write_file(self, path: object, content: object) -> ToolCallResult:
        err = self._path_error(path)
        if err is not None:
            return err
        target = self.resolve(str(path))
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            data = str(content).encode("utf-8", errors="replace")
            target.write_bytes(data)
        except OSError as exc:
            return ToolCallResult(
                ok=False, text=f"error: cannot write {path}: {exc}", is_tool_error=True
            )
        return ToolCallResult(ok=True, text=f"wrote {self.relative(target)} ({len(data)} bytes)")

    def replace_in_file(self, path: object, old: object, new: object) -> ToolCallResult:
        # Exact text both ways: read bytes, decode, write bytes back.
        # No newline conversion in either direction (write_text on
        # Windows would turn "\n" into "\r\n" and corrupt the file).
        err = self._path_error(path)
        if err is not None:
            return err
        target = self.resolve(str(path))
        if not target.is_file():
            return ToolCallResult(
                ok=False, text=f"error: file not found: {path}", is_tool_error=True
            )
        try:
            text = target.read_bytes().decode("utf-8", errors="replace")
        except OSError as exc:
            return ToolCallResult(
                ok=False, text=f"error: cannot read {path}: {exc}", is_tool_error=True
            )
        old_text = str(old)
        new_text = str(new)
        count = text.count(old_text)
        if count == 0:
            return ToolCallResult(
                ok=False, text=f"error: text not found in {path}", is_tool_error=True
            )
        if count > 1:
            return ToolCallResult(
                ok=False,
                text=f"error: text occurs {count} times in {path}, must occur exactly once",
                is_tool_error=True,
            )
        try:
            new_bytes = text.replace(old_text, new_text, 1).encode(
                "utf-8", errors="replace"
            )
            target.write_bytes(new_bytes)
        except OSError as exc:
            return ToolCallResult(
                ok=False, text=f"error: cannot write {path}: {exc}", is_tool_error=True
            )
        return ToolCallResult(ok=True, text=f"replaced in {self.relative(target)}")

    def run_tests(self, timeout: float = 20.0) -> ToolCallResult:
        visible = {
            rel: text
            for rel, text in self.files().items()
            if Path(rel).name.startswith("test_") and Path(rel).name.endswith(".py")
        }
        if not visible:
            return ToolCallResult(
                ok=False, text="error: no visible tests", is_tool_error=True
            )
        workspace_files = self.files()
        result = sandbox.run_hidden_tests(
            workspace_files, {}, visible, timeout=timeout
        )
        output = str(result.output or "")
        header = (
            f"tests run: {result.tests_run}, failures: {result.failures}, "
            f"errors: {result.errors}, skipped: {result.skipped}"
        )
        text = (header + "\n" + output)[:_OUTPUT_CAP]
        return ToolCallResult(ok=result.passed, text=text)

    # -- dispatch --------------------------------------------------------------

    def _path_error(self, path: object) -> ToolCallResult | None:
        """Return an invalid-call result when the path escapes, else None."""
        if not isinstance(path, str):
            return ToolCallResult(
                ok=False, text="error: 'path' must be a string", is_invalid_call=True
            )
        try:
            self.resolve(path)
        except _PathEscape:
            return ToolCallResult(
                ok=False,
                text=f"error: path is outside the workspace: {path!r}",
                is_invalid_call=True,
            )
        except ValueError as exc:
            return ToolCallResult(
                ok=False, text=f"error: {exc}", is_invalid_call=True
            )
        return None

    def execute(self, name: object, args: object, sandbox_timeout: float = 20.0) -> ToolCallResult:
        """Validate and run one tool call. Never raises for model input."""
        if not isinstance(name, str) or name not in _TOOL_PARAMS:
            return ToolCallResult(
                ok=False, text=f"error: unknown tool {name!r}", is_invalid_call=True
            )
        if not isinstance(args, dict):
            return ToolCallResult(
                ok=False, text="error: arguments must be a JSON object", is_invalid_call=True
            )
        expected = _TOOL_PARAMS[name]
        for key in sorted(args):
            if key not in expected:
                return ToolCallResult(
                    ok=False,
                    text=f"error: unexpected parameter '{key}' for tool '{name}'",
                    is_invalid_call=True,
                )
        for key, typ in expected.items():
            if key not in args:
                return ToolCallResult(
                    ok=False,
                    text=f"error: missing parameter '{key}' for tool '{name}'",
                    is_invalid_call=True,
                )
            if not isinstance(args[key], typ):
                return ToolCallResult(
                    ok=False,
                    text=f"error: parameter '{key}' for tool '{name}' must be a string",
                    is_invalid_call=True,
                )
        try:
            if name == "list_files":
                return self.list_files()
            if name == "read_file":
                return self.read_file(args["path"])
            if name == "write_file":
                return self.write_file(args["path"], args["content"])
            if name == "replace_in_file":
                return self.replace_in_file(args["path"], args["old"], args["new"])
            if name == "run_tests":
                return self.run_tests(timeout=sandbox_timeout)
        except Exception as exc:  # defensive: a tool bug should not crash the loop
            return ToolCallResult(
                ok=False, text=f"error: tool failed: {exc}", is_tool_error=True
            )
        return ToolCallResult(
            ok=False, text=f"error: unknown tool {name!r}", is_invalid_call=True
        )


# ---------------------------------------------------------------------------
# Agent loop


def _parse_tool_call(call: object, turn: int, index: int) -> tuple[str, str, object, str]:
    """Return (id, name, parsed_args, echo_arguments).

    Tool calls are dicts ``{"id", "name", "arguments"}`` (the shape
    ``client.ChatResponse`` produces). A call without an id gets a
    generated one (``call_<turn>_<n>``) used in both the echo and the
    answer. ``echo_arguments`` is "{}" when the arguments are not a
    valid JSON object, because some upstreams reject invalid JSON in
    the echoed history.
    """
    if isinstance(call, dict):
        cid = call.get("id")
        name = call.get("name")
        arguments = call.get("arguments")
    else:
        cid = getattr(call, "id", None)
        name = getattr(call, "name", None)
        arguments = getattr(call, "arguments", None)
    cid_text = str(cid) if isinstance(cid, str) and cid else f"call_{turn}_{index}"
    name_text = name if isinstance(name, str) else ""

    if arguments is None:
        return cid_text, name_text, {}, "{}"
    if isinstance(arguments, dict):
        try:
            echo = json.dumps(arguments)
        except (TypeError, ValueError):
            return cid_text, name_text, None, "{}"
        return cid_text, name_text, arguments, echo
    if isinstance(arguments, str):
        try:
            parsed = json.loads(arguments)
        except (ValueError, RecursionError):
            return cid_text, name_text, None, "{}"
        if isinstance(parsed, dict):
            return cid_text, name_text, parsed, arguments
        return cid_text, name_text, None, "{}"
    return cid_text, name_text, None, "{}"


def run_tool_loop(
    bound_client,
    messages: list,
    workspace: Workspace,
    max_turns: int = 20,
    protected: object = None,
    session_id: str | None = None,
    sandbox_timeout: float = 20.0,
) -> LoopResult:
    """Run the model<->workspace loop until a reply has no tool calls.

    ``bound_client.complete(messages, tools=TOOLS, session_id=...)``
    returns a ``client.ChatResponse``. A turn is one model response.
    When tool calls are still coming at ``max_turns``, this turn's
    calls are echoed and answered (so the history stays valid), then
    the loop stops with reason "max_turns"; the (possibly partial)
    workspace is returned for grading. Protected files are *not*
    blocked during the loop; they are checked afterwards
    (protected_ok) and a change fails the task at grading time.
    """
    if not isinstance(max_turns, int) or isinstance(max_turns, bool) or max_turns < 1:
        max_turns = 20

    history = list(messages or [])
    invalid_tool_calls = 0
    tool_errors = 0
    turns = 0
    reason: str | None = None
    final_text = ""
    calls_meta: list = []

    while True:
        response = bound_client.complete(history, tools=TOOLS, session_id=session_id)
        turns += 1

        calls_meta.append(
            {
                "content": response.content or "",
                "usage": {
                    "prompt_tokens": response.prompt_tokens,
                    "completion_tokens": response.completion_tokens,
                },
                "cost": response.cost,
                "latency_s": response.latency_s,
                "served_model": response.served_model,
                "finish_reason": response.finish_reason,
                "retry_count": response.retry_count,
                "retry_wait_s": response.retry_wait_s,
            }
        )

        final_text = str(response.content or "")
        tool_calls = response.tool_calls or []

        if not tool_calls:
            history.append({"role": "assistant", "content": final_text})
            break

        parsed_calls = [
            _parse_tool_call(call, turns, i) for i, call in enumerate(tool_calls)
        ]
        history.append(
            {
                "role": "assistant",
                "content": final_text,
                "tool_calls": [
                    {
                        "id": cid,
                        "type": "function",
                        "function": {"name": name, "arguments": echo},
                    }
                    for cid, name, _args, echo in parsed_calls
                ],
            }
        )
        for cid, name, args, _echo in parsed_calls:
            if args is None:
                invalid_tool_calls += 1
                text = "error: invalid tool arguments"
            else:
                res = workspace.execute(name, args, sandbox_timeout=sandbox_timeout)
                if res.is_invalid_call:
                    invalid_tool_calls += 1
                elif res.is_tool_error:
                    tool_errors += 1
                text = res.text
            history.append({"role": "tool", "tool_call_id": cid, "content": text})

        if turns >= max_turns:
            reason = "max_turns"
            break

    final_files = workspace.files()
    protected_ok = workspace.check_protected(protected) if protected else True
    return LoopResult(
        messages_final=history,
        turns=turns,
        invalid_tool_calls=invalid_tool_calls,
        tool_errors=tool_errors,
        reason=reason,
        final_text=final_text,
        protected_ok=protected_ok,
        calls_meta=calls_meta,
        workspace_files=final_files,
        final_files=final_files,
    )
