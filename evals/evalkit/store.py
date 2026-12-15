"""JSONL run store: one record per attempt, append-only, resumable.

File layout: <results_dir>/<run_id>.jsonl
- Line 1 is the run header:
  {"type": "run", "schema_version": 1, "run_id": ..., "started_at": ISO,
   "config": {...}, "task_hashes": {task_id: sha256}}
- Every later line is one attempt record (see make_attempt_record).

Durability: every write is followed by flush() + os.fsync().
append() is MAIN-THREAD ONLY: concurrent writers would interleave partial
lines and corrupt the file. The runner collects results from its workers
and appends them itself, one at a time.

Resume semantics:
- An attempt whose LAST record is pass/wrong is done (done_keys).
- Every other outcome is run again; the LAST record for a key wins in
  summaries (last_record_wins).
- A half-written last line (killed process: invalid JSON and no trailing
  newline) is truncated by repair() before appending again.
- A valid last line missing its trailing newline gets one appended by
  repair() before appending again, so the next append does not
  concatenate onto it.
- Any other broken line (including an invalid final line that DOES end
  with a newline) is a StoreError: the file is corrupt beyond a killed
  write, and silently dropping records would hide that.
- An empty file is a StoreError: a started run always has a header.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TextIO

__all__ = [
    "SCHEMA_VERSION",
    "StoreError",
    "RunExistsError",
    "RunData",
    "RunStore",
    "make_attempt_record",
    "key_for",
    "load_run",
    "resolve_run_path",
    "repair",
    "done_keys",
    "last_record_wins",
    "verify_task_hashes",
    "now_iso",
]

SCHEMA_VERSION = 1

DONE_OUTCOMES = frozenset({"pass", "wrong"})


class StoreError(Exception):
    """The run file is missing, empty, or corrupt beyond a killed write."""


class RunExistsError(StoreError):
    """A new run was started with the id of an existing run file."""


def now_iso() -> str:
    """Current UTC time as an ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat()


@dataclass
class RunData:
    """Parsed run file: header dict, attempt records, and the byte offset
    up to which the file is valid (smaller than the file size when a
    half-written last line is present)."""

    header: dict
    records: list[dict] = field(default_factory=list)
    valid_upto_bytes: int = 0
    path: Path = field(default_factory=lambda: Path("."))


def key_for(model: str, task_id: str, repeat: int) -> str:
    """Stable per-attempt key: "<model>|<task>|<repeat>"."""
    return f"{model}|{task_id}|{repeat}"


def make_attempt_record(
    key: str,
    model: str,
    task: str,
    category: str = "",
    kind: str = "",
    repeat: int = 0,
    outcome: str = "harness_error",
    reason: str | None = None,
    invalid_tool_calls: int = 0,
    tool_errors: int = 0,
    turns: int = 0,
    latency_s: float | None = None,
    calls: int = 0,
    tokens_prompt: int = 0,
    tokens_completion: int = 0,
    cost: float | None = None,
    cost_unknown_calls: int = 0,
    served_models: list[str] | None = None,
    finish_reason: str | None = None,
    retry_count: int = 0,
    retry_wait_s: float = 0.0,
    error: str | None = None,
    checks: list | None = None,
    rubric: float | None = None,
    judge: dict | None = None,
    test_output: str | None = None,
    answer=None,
    started_at: str | None = None,
    ended_at: str | None = None,
) -> dict:
    """Build one attempt record with the full spec field set.

    Plain dict builder with defaults; the runner fills in the values it
    computed. ``success`` is derived from ``outcome``: True for pass,
    False for wrong, None for every other outcome (the success rate uses
    pass/(pass+wrong); the rest get their own columns).
    ``answer`` is the raw answer text, or for kind=tools the dict of final
    files that differ from start.
    """
    if outcome == "pass":
        success: bool | None = True
    elif outcome == "wrong":
        success = False
    else:
        success = None
    return {
        "type": "attempt",
        "key": key,
        "model": model,
        "task": task,
        "category": category,
        "kind": kind,
        "repeat": repeat,
        "outcome": outcome,
        "success": success,
        "reason": reason,
        "invalid_tool_calls": invalid_tool_calls,
        "tool_errors": tool_errors,
        "turns": turns,
        "latency_s": latency_s,
        "calls": calls,
        "tokens": {"prompt": tokens_prompt, "completion": tokens_completion},
        "cost": cost,
        "cost_unknown_calls": cost_unknown_calls,
        "served_models": list(served_models) if served_models else [],
        "finish_reason": finish_reason,
        "retry_count": retry_count,
        "retry_wait_s": retry_wait_s,
        "error": error,
        "checks": checks,
        "rubric": rubric,
        "judge": judge,
        "test_output": test_output,
        "answer": answer,
        "started_at": started_at,
        "ended_at": ended_at,
    }


def _scan(data: bytes, path: Path) -> tuple[list[dict], int]:
    """Parse newline-delimited JSON objects from ``data``.

    Returns (objects, valid_upto_bytes). A half-written LAST line (invalid
    JSON, no trailing newline - the signature of a killed writer) is
    excluded and valid_upto_bytes points at its start. Any other invalid
    line, or a line that is not a JSON object, raises StoreError.
    """
    objects: list[dict] = []
    valid_upto = 0
    offset = 0
    n = len(data)
    while offset < n:
        nl = data.find(b"\n", offset)
        if nl == -1:
            chunk = data[offset:]
            has_newline = False
            next_offset = n
        else:
            chunk = data[offset:nl]
            has_newline = True
            next_offset = nl + 1
        is_last = next_offset >= n
        try:
            obj = json.loads(chunk.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            if is_last and not has_newline:
                break  # half-written tail: excluded, valid_upto unchanged
            raise StoreError(
                f"run file {str(path)!r}: broken JSON line at byte {offset}: {exc}"
            ) from exc
        if not isinstance(obj, dict):
            raise StoreError(
                f"run file {str(path)!r}: line at byte {offset} is not a JSON object"
            )
        objects.append(obj)
        valid_upto = next_offset
        offset = next_offset
    return objects, valid_upto


def repair(path: str | Path) -> int:
    """Truncate a half-written last line; return bytes kept.

    A half-written last line (invalid JSON, no trailing newline) is
    truncated to the last complete line. A fully valid file whose last
    line lacks a trailing newline gets a single "\\n" appended so the
    next append does not concatenate onto that line. A fully valid file
    already ending with a newline is left unchanged. Raises StoreError
    for an empty file or a broken line anywhere else.
    """
    p = Path(path)
    if not p.is_file():
        raise StoreError(f"run file not found: {str(p)!r}")
    data = p.read_bytes()
    if not data:
        raise StoreError(f"run file {str(p)!r} is empty")
    _objects, valid_upto = _scan(data, p)
    if valid_upto < len(data):
        # Half-written tail: valid_upto ends after a newline (or 0), so
        # truncating leaves the file newline-terminated.
        with open(p, "r+b") as fh:
            fh.truncate(valid_upto)
            fh.flush()
            os.fsync(fh.fileno())
    elif valid_upto == len(data) and not data.endswith(b"\n"):
        with open(p, "ab") as fh:
            fh.write(b"\n")
            fh.flush()
            os.fsync(fh.fileno())
        return len(data) + 1
    return valid_upto


def resolve_run_path(path_or_id: str | Path, results_dir: str | Path | None) -> Path:
    """Resolve "latest", an explicit .jsonl path, or a bare run id."""
    raw = str(path_or_id)
    if raw == "latest":
        if results_dir is None:
            raise StoreError("'latest' needs a results directory")
        candidates = [p for p in Path(results_dir).glob("*.jsonl") if p.is_file()]
        if not candidates:
            raise StoreError(f"no run files (*.jsonl) in {str(results_dir)!r}")
        return max(candidates, key=lambda p: p.stat().st_mtime)
    p = Path(raw)
    if p.suffix == ".jsonl" and p.is_file():
        return p
    if results_dir is not None:
        return Path(results_dir) / f"{raw}.jsonl"
    return p


def load_run(
    path_or_id: str | Path, results_dir: str | Path | None = None
) -> RunData:
    """Read a run file without modifying it.

    A half-written last line is excluded (see RunData.valid_upto_bytes);
    call repair(path) to truncate it before appending again. Raises
    StoreError for a missing/empty file, a broken middle line, a first
    line that is not a run header, or an unsupported schema version.
    """
    path = resolve_run_path(path_or_id, results_dir)
    if not path.is_file():
        raise StoreError(f"run file not found: {str(path)!r}")
    data = path.read_bytes()
    if not data:
        raise StoreError(f"run file {str(path)!r} is empty")
    objects, valid_upto = _scan(data, path)
    if not objects:
        raise StoreError(f"run file {str(path)!r} has no valid lines")
    header = objects[0]
    if header.get("type") != "run":
        raise StoreError(
            f"run file {str(path)!r}: first line is not a run header"
        )
    version = header.get("schema_version")
    if version != SCHEMA_VERSION:
        raise StoreError(
            f"run file {str(path)!r}: unsupported schema_version {version!r} "
            f"(expected {SCHEMA_VERSION})"
        )
    return RunData(
        header=header,
        records=objects[1:],
        valid_upto_bytes=valid_upto,
        path=path,
    )


def last_record_wins(records: list[dict]) -> dict[str, dict]:
    """Map attempt key -> last record for that key, in file order."""
    out: dict[str, dict] = {}
    for record in records:
        key = record.get("key")
        if key:
            out[str(key)] = record
    return out


def done_keys(records: list[dict]) -> set[str]:
    """Keys whose LAST record outcome is pass or wrong (already graded).

    Every other outcome (transient_error, request_error, judge_error,
    judge_conflict, harness_error) is re-run on resume.
    """
    return {
        key
        for key, record in last_record_wins(records).items()
        if record.get("outcome") in DONE_OUTCOMES
    }


def verify_task_hashes(header: dict, current_hashes: dict[str, str]) -> None:
    """Refuse (StoreError naming the task) if any task hash changed
    between the stored header and ``current_hashes``."""
    stored = header.get("task_hashes") or {}
    for tid in sorted(set(stored) | set(current_hashes)):
        if stored.get(tid) != current_hashes.get(tid):
            raise StoreError(
                f"task '{tid}' changed since the run started "
                f"(stored hash {stored.get(tid)!r}, current {current_hashes.get(tid)!r})"
            )


class RunStore:
    """Append-only writer for one run file.

    New run: writes the header line. Refuses (RunExistsError) when the
    file already exists unless resume=True, in which case a half-written
    last line is repaired first and appending continues after it.
    append() must be called from the main thread only (see module
    docstring); every append is flushed and fsynced.
    """

    def __init__(
        self,
        results_dir: str | Path,
        run_id: str,
        config: dict,
        task_hashes: dict[str, str],
        resume: bool = False,
    ) -> None:
        self.results_dir = Path(results_dir)
        self.run_id = run_id
        self.path = self.results_dir / f"{run_id}.jsonl"
        self.results_dir.mkdir(parents=True, exist_ok=True)
        self._fh: TextIO
        self.header: dict
        if self.path.exists():
            if not resume:
                raise RunExistsError(
                    f"run '{run_id}' already exists ({str(self.path)!r}); "
                    "use resume to continue it"
                )
            repair(self.path)
            data = load_run(self.path)
            self.header = data.header
            self._fh = open(self.path, "a", encoding="utf-8")
        else:
            self.header = {
                "type": "run",
                "schema_version": SCHEMA_VERSION,
                "run_id": run_id,
                "started_at": now_iso(),
                "config": config,
                "task_hashes": dict(task_hashes),
            }
            self._fh = open(self.path, "w", encoding="utf-8")
            self._write_line(self.header)

    def _write_line(self, record: dict) -> None:
        self._fh.write(json.dumps(record, ensure_ascii=True) + "\n")
        self._fh.flush()
        os.fsync(self._fh.fileno())

    def append(self, record: dict) -> None:
        """Append one record (main thread only), flush + fsync."""
        if self._fh.closed:
            raise StoreError(f"run store for '{self.run_id}' is closed")
        self._write_line(record)

    def close(self) -> None:
        if not self._fh.closed:
            self._fh.close()

    def __enter__(self) -> "RunStore":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
