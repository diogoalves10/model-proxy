"""Task loading/validation and prompt building for the eval harness.

Structural separation (security-relevant):
- ``TaskSpec`` is grader-side only: it knows the folder and can load
  hidden/ and solution/ files.
- ``TaskView`` is model-side only: it carries exactly what a model may
  see (prompt, start files, answer file, max turns). It has NO folder
  path and NO hidden/solution access, so ``build_*_prompt(view)`` and
  the later message builder physically cannot leak hidden content.
- ``load_hidden_files`` / ``load_solution_files`` are used only by the
  grader and the canned (dry-run) client.

Task folder layout:
  <tasks_root>/<id>/task.json
  code/tools kinds:  start/  hidden/  solution/   (all required)
  plan kind:         solution/plan.json and solution/bad_plan.json

task.json fields:
  common:          id, kind ("code"|"tools"|"plan"),
                   category ("execution"|"planning"), title, source, prompt
  kind code:       answer_file
  kind tools:      max_turns (default 20), optional protected [paths]
  kind plan:       checks, rubric, pass_score
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

__all__ = [
    "TaskError",
    "TaskSpec",
    "TaskView",
    "load_tasks",
    "select_tasks",
    "task_fingerprint",
    "load_hidden_files",
    "load_solution_files",
    "to_view",
    "build_code_prompt",
    "build_tool_prompt",
    "build_plan_prompt",
    "build_prompt",
]

KINDS = frozenset({"code", "tools", "plan"})
CATEGORIES = frozenset({"execution", "planning"})
_COMMON_FIELDS = ("id", "kind", "category", "title", "source", "prompt")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class TaskError(ValueError):
    """Raised for any invalid task definition. Message names task + field."""


@dataclass(frozen=True)
class TaskSpec:
    """Grader-side view of a task. Never sent to a model."""

    id: str
    kind: str
    category: str
    title: str
    source: str
    prompt: str
    answer_file: str | None = None
    max_turns: int | None = None
    protected: tuple[str, ...] = ()
    checks: tuple[dict, ...] = ()
    rubric: tuple[dict, ...] = ()
    pass_score: float | None = None
    folder: Path = field(default_factory=lambda: Path("."))
    raw: dict = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class TaskView:
    """Model-side view. Deliberately has no folder/hidden/solution access."""

    id: str
    kind: str
    category: str
    title: str
    prompt: str
    start_files: dict[str, str]  # relpath -> content (start/ only)
    answer_file: str | None = None
    max_turns: int | None = None


def _is_path_escape(value: object) -> bool:
    """True if a task.json relative path is absolute or contains '..'."""
    if not isinstance(value, str) or not value.strip():
        return True
    p = value.replace("\\", "/")
    if p.startswith("/") or p.endswith("/"):
        return True
    # Drive letter (C:/...) or UNC-ish.
    if len(p) >= 2 and p[1] == ":":
        return True
    parts = p.split("/")
    return any(part in ("..", "") for part in parts)


def _read_task_json(folder: Path) -> dict:
    path = folder / "task.json"
    if not path.is_file():
        raise TaskError(f"task '{folder.name}': missing task.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise TaskError(f"task '{folder.name}': cannot read task.json: {exc}") from exc
    except ValueError as exc:
        raise TaskError(f"task '{folder.name}': task.json is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise TaskError(f"task '{folder.name}': task.json must be a JSON object")
    return data


def _require_str(data: dict, tid: str, name: str) -> str:
    value = data.get(name)
    if not isinstance(value, str) or not value.strip():
        raise TaskError(f"task '{tid}': field '{name}' must be a non-empty string")
    return value


def _check_relpath(tid: str, name: str, value: object) -> str:
    if _is_path_escape(value):
        raise TaskError(
            f"task '{tid}': field '{name}' value {value!r} is not a safe relative path"
        )
    return str(value).replace("\\", "/")


def _finite_number(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return float(value) == float(value) and abs(float(value)) != float("inf")


# Allowed keys per check type. Unknown keys are an error at load time;
# a typo must not silently become a different check after the model
# was paid. Types mirror evalkit.graders.KNOWN_CHECK_TYPES.
_CHECK_KEYS: dict[str, frozenset[str]] = {
    "shape": frozenset({"type"}),
    "step_count": frozenset({"type", "min", "max"}),
    "files_known": frozenset({"type", "allowed"}),
    "files_covered": frozenset({"type", "required"}),
    "file_order": frozenset({"type", "first", "then", "any_first"}),
    "no_parallel_conflict": frozenset({"type"}),
    "field_equals": frozenset({"type", "path", "value"}),
    "field_set_equals": frozenset({"type", "path", "values"}),
    "field_set_equals_any": frozenset({"type", "path", "variants"}),
    "field_number": frozenset({"type", "path", "min", "max"}),
    "every_step_verified": frozenset({"type"}),
    "not_touched": frozenset({"type", "files"}),
    "parallel_width": frozenset({"type", "min"}),
}


def _check_str(tid: str, i: int, chk: dict, field_name: str) -> str:
    value = chk.get(field_name)
    if not isinstance(value, str) or not value:
        raise TaskError(
            f"task '{tid}': checks[{i}] field '{field_name}' must be a non-empty string"
        )
    return value


def _check_str_list(tid: str, i: int, chk: dict, field_name: str) -> list:
    value = chk.get(field_name)
    if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
        raise TaskError(
            f"task '{tid}': checks[{i}] field '{field_name}' must be a list of strings"
        )
    return value


def _check_bound(tid: str, i: int, chk: dict, field_name: str) -> None:
    if field_name in chk and chk[field_name] is not None:
        if not _finite_number(chk[field_name]):
            raise TaskError(
                f"task '{tid}': checks[{i}] field '{field_name}' "
                "must be a finite number"
            )


def _validate_check_spec(tid: str, i: int, chk: object) -> None:
    """Validate one plan check spec at load time (task + field named)."""
    if not isinstance(chk, dict) or "type" not in chk:
        raise TaskError(f"task '{tid}': checks[{i}] must be an object with a 'type'")
    ctype = chk["type"]
    if not isinstance(ctype, str) or ctype not in _CHECK_KEYS:
        raise TaskError(
            f"task '{tid}': checks[{i}] field 'type' is unknown check type {ctype!r}"
        )
    extra = sorted(set(chk) - _CHECK_KEYS[ctype])
    if extra:
        raise TaskError(
            f"task '{tid}': checks[{i}] ({ctype}) has unknown field(s): "
            + ", ".join(repr(e) for e in extra)
        )
    if ctype in ("shape", "no_parallel_conflict", "every_step_verified"):
        return
    if ctype == "step_count":
        _check_bound(tid, i, chk, "min")
        _check_bound(tid, i, chk, "max")
        if "min" in chk and "max" in chk and chk["min"] is not None and chk["max"] is not None:
            if float(chk["min"]) > float(chk["max"]):
                raise TaskError(
                    f"task '{tid}': checks[{i}] field 'min' is greater than field 'max'"
                )
    elif ctype == "files_known":
        _check_str_list(tid, i, chk, "allowed")
    elif ctype == "files_covered":
        _check_str_list(tid, i, chk, "required")
    elif ctype == "file_order":
        _check_str(tid, i, chk, "first")
        _check_str(tid, i, chk, "then")
        if not isinstance(chk.get("any_first", False), bool):
            raise TaskError(
                f"task '{tid}': checks[{i}] field 'any_first' must be true or false"
            )
    elif ctype == "field_equals":
        _check_str(tid, i, chk, "path")
        if "value" not in chk:
            raise TaskError(f"task '{tid}': checks[{i}] missing field 'value'")
    elif ctype == "field_set_equals":
        _check_str(tid, i, chk, "path")
        if not isinstance(chk.get("values"), list):
            raise TaskError(
                f"task '{tid}': checks[{i}] field 'values' must be a list"
            )
    elif ctype == "field_set_equals_any":
        _check_str(tid, i, chk, "path")
        variants = chk.get("variants")
        if not isinstance(variants, list) or not variants:
            raise TaskError(
                f"task '{tid}': checks[{i}] field 'variants' must be a non-empty list"
            )
        for variant in variants:
            if not isinstance(variant, list) or not variant or any(
                not isinstance(v, str) or not v for v in variant
            ):
                raise TaskError(
                    f"task '{tid}': checks[{i}] field 'variants' must be a list "
                    "of non-empty lists of non-empty strings"
                )
    elif ctype == "field_number":
        _check_str(tid, i, chk, "path")
        _check_bound(tid, i, chk, "min")
        _check_bound(tid, i, chk, "max")
        if "min" in chk and "max" in chk and chk["min"] is not None and chk["max"] is not None:
            if float(chk["min"]) > float(chk["max"]):
                raise TaskError(
                    f"task '{tid}': checks[{i}] field 'min' is greater than field 'max'"
                )
    elif ctype == "not_touched":
        _check_str_list(tid, i, chk, "files")
    elif ctype == "parallel_width":
        if "min" not in chk or chk["min"] is None:
            raise TaskError(f"task '{tid}': checks[{i}] missing field 'min'")
        if not _finite_number(chk["min"]):
            raise TaskError(
                f"task '{tid}': checks[{i}] field 'min' must be a finite number"
            )


def _load_one(folder: Path) -> TaskSpec:
    data = _read_task_json(folder)
    tid = folder.name

    for name in _COMMON_FIELDS:
        if name not in data:
            raise TaskError(f"task '{tid}': missing required field '{name}'")

    if data.get("id") != tid:
        raise TaskError(
            f"task '{tid}': field 'id' is {data.get('id')!r} but the folder is '{tid}'"
        )
    if not _ID_RE.match(tid):
        raise TaskError(f"task '{tid}': folder name is not a valid task id")

    kind = data.get("kind")
    if kind not in KINDS:
        raise TaskError(
            f"task '{tid}': field 'kind' must be one of {sorted(KINDS)}, got {kind!r}"
        )
    category = data.get("category")
    if category not in CATEGORIES:
        raise TaskError(
            f"task '{tid}': field 'category' must be one of "
            f"{sorted(CATEGORIES)}, got {category!r}"
        )

    title = _require_str(data, tid, "title")
    source = _require_str(data, tid, "source")
    prompt = _require_str(data, tid, "prompt")

    answer_file: str | None = None
    max_turns: int | None = None
    protected: tuple[str, ...] = ()
    checks: tuple[dict, ...] = ()
    rubric: tuple[dict, ...] = ()
    pass_score: float | None = None

    if kind in ("code", "tools"):
        for sub in ("start", "hidden", "solution"):
            if not (folder / sub).is_dir():
                raise TaskError(f"task '{tid}': missing required folder '{sub}/'")
        hidden_tests = [
            p
            for p in (folder / "hidden").rglob("*")
            if p.is_file()
            and p.name.startswith("test")
            and p.name.endswith(".py")
        ]
        if not hidden_tests:
            raise TaskError(
                f"task '{tid}': folder 'hidden/' must contain at least one test file"
            )

    if kind == "code":
        if "answer_file" not in data:
            raise TaskError(f"task '{tid}': missing required field 'answer_file'")
        answer_file = _check_relpath(tid, "answer_file", data.get("answer_file"))

    elif kind == "tools":
        max_turns = data.get("max_turns", 20)
        if isinstance(max_turns, bool) or not isinstance(max_turns, int) or max_turns < 1:
            raise TaskError(f"task '{tid}': field 'max_turns' must be a positive integer")
        prot = data.get("protected", [])
        if not isinstance(prot, list):
            raise TaskError(f"task '{tid}': field 'protected' must be a list of paths")
        protected = tuple(_check_relpath(tid, "protected", p) for p in prot)
        start_root = folder / "start"
        for rel in protected:
            if not (start_root / rel).is_file():
                raise TaskError(
                    f"task '{tid}': field 'protected' path '{rel}' "
                    "does not exist in start/"
                )

    elif kind == "plan":
        solution = folder / "solution"
        if not solution.is_dir():
            raise TaskError(f"task '{tid}': missing required folder 'solution/'")
        for name in ("plan.json", "bad_plan.json"):
            if not (solution / name).is_file():
                raise TaskError(f"task '{tid}': missing required file 'solution/{name}'")
        if "checks" not in data:
            raise TaskError(f"task '{tid}': missing required field 'checks'")
        raw_checks = data.get("checks")
        if not isinstance(raw_checks, list) or not raw_checks:
            raise TaskError(f"task '{tid}': field 'checks' must be a non-empty list")
        for i, chk in enumerate(raw_checks):
            _validate_check_spec(tid, i, chk)
        checks = tuple(raw_checks)
        if "rubric" not in data:
            raise TaskError(f"task '{tid}': missing required field 'rubric'")
        raw_rubric = data.get("rubric")
        if not isinstance(raw_rubric, list) or not raw_rubric:
            raise TaskError(f"task '{tid}': field 'rubric' must be a non-empty list")
        rubric_ids: set[str] = set()
        for i, item in enumerate(raw_rubric):
            if not isinstance(item, dict):
                raise TaskError(f"task '{tid}': rubric[{i}] must be an object")
            for f in ("id", "weight", "criterion"):
                if f not in item:
                    raise TaskError(f"task '{tid}': rubric[{i}] missing field '{f}'")
            rid = item["id"]
            if not isinstance(rid, str) or not rid.strip():
                raise TaskError(
                    f"task '{tid}': rubric[{i}] field 'id' must be a non-empty string"
                )
            if rid in rubric_ids:
                raise TaskError(
                    f"task '{tid}': rubric[{i}] duplicate rubric id '{rid}'"
                )
            rubric_ids.add(rid)
            weight = item["weight"]
            if (
                isinstance(weight, bool)
                or not isinstance(weight, (int, float))
                or not _finite_number(weight)
                or float(weight) < 0
            ):
                raise TaskError(
                    f"task '{tid}': rubric[{i}] ('{rid}') field 'weight' "
                    "must be a finite non-negative number"
                )
            if not isinstance(item["criterion"], str) or not item["criterion"].strip():
                raise TaskError(
                    f"task '{tid}': rubric[{i}] ('{rid}') field 'criterion' "
                    "must be a non-empty string"
                )
        if sum(float(item["weight"]) for item in raw_rubric) <= 0:
            raise TaskError(
                f"task '{tid}': field 'rubric' weights must sum to a positive number"
            )
        rubric = tuple(raw_rubric)
        if "pass_score" not in data:
            raise TaskError(f"task '{tid}': missing required field 'pass_score'")
        ps = data.get("pass_score")
        if isinstance(ps, bool) or not isinstance(ps, (int, float)) or not _finite_number(ps) or not (0.0 <= ps <= 1.0):
            raise TaskError(f"task '{tid}': field 'pass_score' must be a number in [0, 1]")
        pass_score = float(ps)

    return TaskSpec(
        id=tid,
        kind=str(kind),
        category=str(category),
        title=title,
        source=source,
        prompt=prompt,
        answer_file=answer_file,
        max_turns=max_turns,
        protected=protected,
        checks=checks,
        rubric=rubric,
        pass_score=pass_score,
        folder=folder,
        raw=data,
    )


def load_tasks(tasks_root: str | Path) -> list[TaskSpec]:
    """Load and validate every task under ``tasks_root``, sorted by id."""
    root = Path(tasks_root)
    if not root.is_dir():
        raise TaskError(f"tasks root {str(root)!r} is not a directory")
    folders = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name)
    seen: dict[str, Path] = {}
    specs: list[TaskSpec] = []
    for folder in folders:
        spec = _load_one(folder)
        if spec.id in seen:
            raise TaskError(
                f"task '{spec.id}': duplicate task id "
                f"(folders '{seen[spec.id].name}' and '{folder.name}')"
            )
        seen[spec.id] = folder
        specs.append(spec)
    specs.sort(key=lambda s: s.id)
    return specs


def select_tasks(
    tasks: list[TaskSpec], selector: str | None
) -> list[TaskSpec]:
    """Select tasks by comma-separated ids, "execution", "planning" or "all".

    None/empty means "all". Unknown ids raise TaskError.
    """
    if selector is None or not str(selector).strip():
        return list(tasks)
    parts = [p.strip() for p in str(selector).split(",") if p.strip()]
    if not parts or parts == ["all"]:
        return list(tasks)
    by_id = {t.id: t for t in tasks}
    chosen: list[TaskSpec] = []
    seen: set[str] = set()
    for part in parts:
        if part == "all":
            members = list(tasks)
        elif part in CATEGORIES:
            members = [t for t in tasks if t.category == part]
        elif part in by_id:
            members = [by_id[part]]
        else:
            raise TaskError(f"unknown task selector {part!r}")
        for t in members:
            if t.id not in seen:
                seen.add(t.id)
                chosen.append(t)
    return chosen


def task_fingerprint(folder: str | Path) -> str:
    """SHA-256 hex over the whole task folder (sorted relpaths + bytes)."""
    root = Path(folder)
    if not root.is_dir():
        raise TaskError(f"task folder {str(root)!r} is not a directory")
    h = hashlib.sha256()
    files = sorted(
        (p for p in root.rglob("*") if p.is_file()),
        key=lambda p: p.relative_to(root).as_posix(),
    )
    for path in files:
        rel = path.relative_to(root).as_posix()
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        h.update(path.read_bytes())
        h.update(b"\0")
    return h.hexdigest()


def _load_tree(folder: Path, sub: str) -> dict[str, str]:
    base = folder / sub
    out: dict[str, str] = {}
    if not base.is_dir():
        return out
    for path in sorted(base.rglob("*"), key=lambda p: p.relative_to(base).as_posix()):
        if path.is_file():
            rel = path.relative_to(base).as_posix()
            out[rel] = path.read_text(encoding="utf-8")
    return out


def load_hidden_files(task: TaskSpec) -> dict[str, str]:
    """Grader/canned only. Never call while building model requests."""
    return _load_tree(task.folder, "hidden")


def load_solution_files(task: TaskSpec) -> dict[str, str]:
    """Grader/canned only. Never call while building model requests."""
    return _load_tree(task.folder, "solution")


def to_view(task: TaskSpec) -> TaskView:
    """Build the model-side view: start files only, no folder access."""
    return TaskView(
        id=task.id,
        kind=task.kind,
        category=task.category,
        title=task.title,
        prompt=task.prompt,
        start_files=_load_tree(task.folder, "start") if task.kind in ("code", "tools") else {},
        answer_file=task.answer_file,
        max_turns=task.max_turns,
    )


def _fence_for(content: str, lang: str = "") -> str:
    # Pick a backtick fence longer than any backtick run inside the content
    # so embedded fences cannot break out.
    longest = 0
    run = 0
    for ch in content:
        if ch == "`":
            run += 1
            longest = max(longest, run)
        else:
            run = 0
    fence = "`" * max(3, longest + 1)
    body = content if content.endswith("\n") or content == "" else content + "\n"
    return f"{fence}{lang}\n{body}{fence}"


def build_code_prompt(view: TaskView) -> str:
    """Prompt for kind=code: instructions + start files + fixed reply rule."""
    parts: list[str] = [view.prompt]
    for relpath in sorted(view.start_files):
        content = view.start_files[relpath]
        parts.append(f"File: {relpath}\n{_fence_for(content)}")
    answer = view.answer_file or "the answer file"
    parts.append(
        f"Reply with the complete new content of {answer} in one ```python code block."
    )
    return "\n\n".join(parts)


def build_tool_prompt(view: TaskView) -> str:
    """Prompt for kind=tools.

    Decision: include the start file list (names only, no contents) so the
    model knows the workspace layout; contents are fetched with read_file.
    """
    parts: list[str] = [view.prompt]
    if view.start_files:
        listing = "\n".join(f"- {p}" for p in sorted(view.start_files))
        parts.append("Files in the workspace:\n" + listing)
    parts.append(
        "Use the available tools to inspect and edit the workspace files, "
        "then reply with a short summary of what you changed."
    )
    return "\n\n".join(parts)


def build_plan_prompt(view: TaskView) -> str:
    """Prompt for kind=plan: task.json prompt already states the JSON shape."""
    return view.prompt


def build_prompt(view: TaskView) -> str:
    """Dispatch on view.kind. Accepts ONLY a TaskView (structural guarantee)."""
    if view.kind == "code":
        return build_code_prompt(view)
    if view.kind == "tools":
        return build_tool_prompt(view)
    if view.kind == "plan":
        return build_plan_prompt(view)
    raise TaskError(f"task '{view.id}': unknown kind {view.kind!r}")
