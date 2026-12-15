"""Deterministic graders: code (via sandbox), plan checks, rubric.

These functions are pure over their parsed inputs except for the code
graders, which delegate the actual test run to ``evalkit.sandbox``.
Plan and rubric grading never raise on weird model output (nulls,
numbers where strings are expected, nested lists, NaN, ...): that is a
failed check with an explanation, not an exception. The one exception
is an unknown check type in the *task spec*, which raises ValueError
because that is a harness/task bug, not model behaviour.

Plan check results are dicts {"check": <type>, "ok": bool,
"detail": str}, one per entry in the checks spec, in spec order. The
"shape" check is always evaluated first internally; when it fails,
every other check is reported as {"ok": False, "detail": "shape
failed"} instead of crashing on a malformed plan.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .sandbox import run_hidden_tests

__all__ = [
    "CodeGrade",
    "PlanGrade",
    "MAX_PLAN_STEPS",
    "grade_code",
    "grade_tools_workspace",
    "run_plan_checks",
    "grade_plan",
    "score_rubric",
]

MAX_PLAN_STEPS = 40


# ---------------------------------------------------------------------------
# Code grading


@dataclass
class CodeGrade:
    """Outcome of grading model code against hidden tests."""

    ok: bool
    reason: str  # "pass" | sandbox reason | "protected_changed" | "visible_tests_failed"
    output: str  # capped test output
    tests_run: int = 0
    failures: int = 0
    errors: int = 0
    skipped: int = 0
    expected: int = 0

    @property
    def passed(self) -> bool:
        return self.ok


@dataclass
class PlanGrade:
    """Outcome of the deterministic plan checks."""

    checks: list[dict] = field(default_factory=list)
    all_ok: bool = True

    @property
    def ok(self) -> bool:
        return self.all_ok


def _valid_timeout(timeout: object) -> float:
    if isinstance(timeout, bool):
        return 20.0
    try:
        value = float(timeout)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 20.0
    if math.isnan(value) or math.isinf(value) or value <= 0:
        return 20.0
    return value


def _norm_relpath(key: object) -> str:
    text = str(key).replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text.lstrip("/")


def _to_files_dict(value: object, answer_file: str | None = None) -> dict[str, str]:
    """Coerce caller-supplied file mappings to {relpath: str} for sandbox."""
    if value is None:
        return {}
    if isinstance(value, str):
        return {_norm_relpath(answer_file): value} if answer_file else {}
    if isinstance(value, dict):
        out: dict[str, str] = {}
        for rel, content in value.items():
            if isinstance(content, bytes):
                text = content.decode("utf-8", errors="replace")
            elif isinstance(content, str):
                text = content
            else:
                text = str(content)
            out[_norm_relpath(rel)] = text
        return out
    return {}


def _grade_files(
    start_files: dict[str, str],
    model_files: dict[str, str],
    hidden_files: dict[str, str],
    timeout: float,
) -> CodeGrade:
    result = run_hidden_tests(start_files, model_files, hidden_files, timeout=timeout)
    return CodeGrade(
        ok=bool(result.passed),
        reason=str(result.reason),
        output=str(result.output),
        tests_run=int(result.tests_run),
        failures=int(result.failures),
        errors=int(result.errors),
        skipped=int(result.skipped),
        expected=int(result.expected),
    )


def grade_code(
    answer_file: str | None,
    start_files: object,
    model_files: object,
    hidden_files: object,
    timeout: float = 20.0,
) -> CodeGrade:
    """Grade a code-kind answer against the hidden tests via the sandbox.

    ``model_files`` is normally {answer_file: parsed_code}; a bare string
    is treated as the answer file content. When model_files does not
    contain answer_file, the sandbox still writes the start files first,
    so an unchanged start file is graded as-is (and fails if it carries
    the bug, as intended).
    """
    start = _to_files_dict(start_files)
    model = _to_files_dict(model_files, answer_file)
    hidden = _to_files_dict(hidden_files)
    return _grade_files(start, model, hidden, _valid_timeout(timeout))


def _is_test_file(relpath: str) -> bool:
    """Same visible/hidden test-file rule the sandbox uses: a file whose
    name starts with ``test`` and ends with ``.py``."""
    name = relpath.replace("\\", "/").rsplit("/", 1)[-1]
    return name.startswith("test") and name.endswith(".py")


def grade_tools_workspace(
    start_files: object,
    workspace_files: object = None,
    hidden_files: object = None,
    timeout: float = 20.0,
    protected: object = None,
) -> CodeGrade:
    """Grade a tools-kind final workspace against hidden and visible tests.

    Run order and precedence (each step short-circuits the next):

    1. Protected check: when ``protected`` paths are given, any byte
       change to a protected file fails with "protected_changed" (the
       tool loop's post-check normally catches this first).
    2. Hidden tests: the hidden suite is authoritative. A hidden failure
       is returned unchanged, with its own reason and output.
    3. Visible tests: only when the hidden suite passes, the visible
       test files from the final workspace (name starts with ``test``
       and ends with ``.py``, excluding any relpath that is also a
       hidden file - hidden wins) are run through the sandbox the same
       way. If there are no visible files, the grade passes on the
       hidden result alone. If the visible run fails, the grade fails
       with reason "visible_tests_failed" and the visible run's output
       prefixed with "visible tests failed:".

    The visible files are model-writable, so this catches only "the
    visible tests were not updated to the new behaviour" (e.g. a
    workspace that restores the start visible test still asserting the
    old name). A workspace that guts its visible tests to trivially
    passing ones still passes the visible run; that is fine, because
    the hidden tests remain the real grade.

    This doubles the sandbox cost for tools tasks that ship a visible
    test file. ``grade_code`` is unchanged: code tasks reply with one
    file content and have no visible test file to run.
    """
    start = _to_files_dict(start_files)
    workspace = _to_files_dict(workspace_files)
    hidden = _to_files_dict(hidden_files)

    if protected:
        try:
            protected_list = list(protected)  # type: ignore[arg-type]
        except TypeError:
            protected_list = [protected]  # type: ignore[list-item]
        for path in protected_list:
            rel = _norm_relpath(path)
            if workspace.get(rel) != start.get(rel):
                return CodeGrade(
                    ok=False,
                    reason="protected_changed",
                    output=f"protected file changed: {rel}",
                )

    grade = _grade_files(start, workspace, hidden, _valid_timeout(timeout))
    if not grade.ok:
        return grade

    visible = {
        rel: content
        for rel, content in workspace.items()
        if _is_test_file(rel) and rel not in hidden
    }
    if not visible:
        return grade

    visible_result = run_hidden_tests(
        start, workspace, visible, timeout=_valid_timeout(timeout)
    )
    if visible_result.passed:
        return grade
    return CodeGrade(
        ok=False,
        reason="visible_tests_failed",
        output="visible tests failed:\n" + str(visible_result.output),
        tests_run=int(visible_result.tests_run),
        failures=int(visible_result.failures),
        errors=int(visible_result.errors),
        skipped=int(visible_result.skipped),
        expected=int(visible_result.expected),
    )


# ---------------------------------------------------------------------------
# Plan checks


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_finite_number(value: object) -> bool:
    if not _is_number(value):
        return False
    return not (isinstance(value, float) and (math.isnan(value) or math.isinf(value)))


def _strict_eq(a: object, b: object) -> bool:
    """Equality with JSON-flavoured type strictness.

    bool is not int (True != 1), NaN equals nothing, numbers compare
    across int/float, lists/dicts compare recursively.
    """
    try:
        if isinstance(a, bool) or isinstance(b, bool):
            return type(a) is bool and type(b) is bool and a == b
        if _is_number(a) and _is_number(b):
            if isinstance(a, float) and math.isnan(a):
                return False
            if isinstance(b, float) and math.isnan(b):
                return False
            return bool(a == b)
        if isinstance(a, list) and isinstance(b, list):
            return len(a) == len(b) and all(_strict_eq(x, y) for x, y in zip(a, b))
        if isinstance(a, dict) and isinstance(b, dict):
            if set(a.keys()) != set(b.keys()):
                return False
            return all(_strict_eq(a[k], b[k]) for k in a)
        if type(a) is not type(b):
            # Allow subclasses of str etc. to compare by value.
            if isinstance(a, str) and isinstance(b, str):
                return a == b
            return False
        return bool(a == b)
    except Exception:
        return False


def _short(value: object, limit: int = 80) -> str:
    try:
        text = repr(value)
    except Exception:
        text = "<unrepresentable>"
    text = text.replace("\n", " ")
    if len(text) > limit:
        text = text[:limit] + "..."
    return text


def _step_label(step: object, index: int) -> str:
    if isinstance(step, dict):
        sid = step.get("id")
        if isinstance(sid, str):
            return f"step '{sid}'"
    return f"step {index}"


def _shape_validate(plan: object) -> tuple[bool, str, list[dict] | None]:
    """Validate plan shape. Returns (ok, detail, steps_or_None)."""
    if not isinstance(plan, dict):
        return False, "plan is not an object", None
    if "steps" not in plan:
        return False, "missing 'steps'", None
    steps = plan.get("steps")
    if not isinstance(steps, list):
        return False, "'steps' must be a list", None
    if len(steps) == 0:
        return False, "'steps' is empty", None
    if len(steps) > MAX_PLAN_STEPS:
        return False, f"too many steps ({len(steps)} > {MAX_PLAN_STEPS})", None

    required = ("id", "title", "files", "depends_on", "verify")
    for i, step in enumerate(steps):
        label = _step_label(step, i)
        if not isinstance(step, dict):
            return False, f"{label} is not an object", None
        for name in required:
            if name not in step:
                return False, f"{label} missing '{name}'", None
        if not isinstance(step.get("id"), str):
            return False, f"{label}: 'id' must be a string", None
        if not isinstance(step.get("title"), str):
            return False, f"{label}: 'title' must be a string", None
        files = step.get("files")
        if not isinstance(files, list) or any(not isinstance(f, str) for f in files):
            return False, f"{label}: 'files' must be a list of strings", None
        deps = step.get("depends_on")
        if not isinstance(deps, list) or any(not isinstance(d, str) for d in deps):
            return False, f"{label}: 'depends_on' must be a list of strings", None
        if not isinstance(step.get("verify"), str):
            return False, f"{label}: 'verify' must be a string", None

    ids = [str(step["id"]) for step in steps]
    seen: set[str] = set()
    for sid in ids:
        if sid in seen:
            return False, f"duplicate step id '{sid}'", None
        seen.add(sid)
    id_set = set(ids)
    for step in steps:
        for dep in step["depends_on"]:
            if dep not in id_set:
                return False, f"step '{step['id']}' depends on unknown step '{dep}'", None

    # Cycle check (Kahn): repeatedly remove steps whose deps are all removed.
    remaining = {str(s["id"]): set(s["depends_on"]) for s in steps}
    removed: set[str] = set()
    while len(removed) < len(remaining):
        ready = [sid for sid, deps in remaining.items() if sid not in removed and deps <= removed]
        if not ready:
            return False, "dependency cycle detected", None
        removed.update(ready)

    return True, "ok", list(steps)


class _PlanContext:
    """Precomputed views over a shape-valid plan."""

    def __init__(self, plan: dict, steps: list[dict]) -> None:
        self.plan = plan
        self.steps = steps
        self.by_id: dict[str, dict] = {str(s["id"]): s for s in steps}
        self.ancestors: dict[str, set[str]] = {}
        for sid in self.by_id:
            seen: set[str] = set()
            stack = list(self.by_id[sid]["depends_on"])
            while stack:
                cur = stack.pop()
                if cur in seen:
                    continue
                seen.add(cur)
                node = self.by_id.get(cur)
                if node is not None:
                    stack.extend(node["depends_on"])
            self.ancestors[sid] = seen
        self.all_files: list[str] = []
        for step in steps:
            self.all_files.extend(step["files"])
        self.all_file_set = set(self.all_files)

    def independent(self, a: str, b: str) -> bool:
        """True when neither step depends (transitively) on the other."""
        return a not in self.ancestors.get(b, set()) and b not in self.ancestors.get(a, set())


def _lookup_path(obj: object, path: object) -> tuple[bool, object]:
    if not isinstance(path, str) or not path:
        return False, None
    cur: object = obj
    for part in path.split("."):
        if isinstance(cur, dict):
            if part not in cur:
                return False, None
            cur = cur[part]
        elif isinstance(cur, list):
            if not part.lstrip("-").isdigit():
                return False, None
            try:
                idx = int(part)
            except ValueError:
                return False, None
            if idx < 0 or idx >= len(cur):
                return False, None
            cur = cur[idx]
        else:
            return False, None
    return True, cur


def _spec_str_list(spec: dict, key: str) -> list[str] | None:
    value = spec.get(key)
    if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
        return None
    return list(value)


def _spec_bound(spec: dict, key: str) -> tuple[object, bool]:
    """(bound_or_None, valid). Missing/None bound means unbounded."""
    if key not in spec or spec.get(key) is None:
        return None, True
    value = spec.get(key)
    if not _is_finite_number(value):
        return None, False
    return value, True


def _invalid_spec(what: str) -> tuple[bool, str]:
    return False, f"invalid check spec: {what}"


# -- individual checks: each returns (ok, detail); "ok" detail means success


def _check_step_count(ctx: _PlanContext, spec: dict) -> tuple[bool, str]:
    lo, ok_lo = _spec_bound(spec, "min")
    hi, ok_hi = _spec_bound(spec, "max")
    if not ok_lo:
        return _invalid_spec("'min' must be a finite number")
    if not ok_hi:
        return _invalid_spec("'max' must be a finite number")
    n = len(ctx.steps)
    if lo is not None and n < lo:  # type: ignore[operator]
        return False, f"{n} steps, below min {lo}"
    if hi is not None and n > hi:  # type: ignore[operator]
        return False, f"{n} steps, above max {hi}"
    return True, "ok"


def _check_files_known(ctx: _PlanContext, spec: dict) -> tuple[bool, str]:
    allowed = _spec_str_list(spec, "allowed")
    if allowed is None:
        return _invalid_spec("'allowed' must be a list of strings")
    unknown = sorted(ctx.all_file_set - set(allowed))
    if unknown:
        return False, "unknown files: " + ", ".join(unknown)
    return True, "ok"


def _check_files_covered(ctx: _PlanContext, spec: dict) -> tuple[bool, str]:
    required = _spec_str_list(spec, "required")
    if required is None:
        return _invalid_spec("'required' must be a list of strings")
    missing = [f for f in required if f not in ctx.all_file_set]
    if missing:
        return False, "missing files: " + ", ".join(missing)
    return True, "ok"


def _check_file_order(ctx: _PlanContext, spec: dict) -> tuple[bool, str]:
    first = spec.get("first")
    then = spec.get("then")
    if not isinstance(first, str) or not isinstance(then, str):
        return _invalid_spec("'first' and 'then' must be strings")
    a_steps = [str(s["id"]) for s in ctx.steps if first in s["files"]]
    b_steps = [str(s["id"]) for s in ctx.steps if then in s["files"]]
    if not a_steps:
        return False, f"file '{first}' is not present"
    if not b_steps:
        return False, f"file '{then}' is not present"
    if spec.get("any_first") is True:
        # One earlier step with 'first' is enough; later ones may follow.
        for b in b_steps:
            if len(a_steps) == 1 and a_steps == b_steps:
                continue
            if not ctx.ancestors.get(b, set()) & set(a_steps):
                return False, (
                    f"step '{b}' touches '{then}' but depends on no earlier "
                    f"step which touches '{first}'"
                )
        return True, "ok"
    sole = len(set(a_steps) | set(b_steps)) == 1
    for b in b_steps:
        for a in a_steps:
            if a == b:
                if sole:
                    continue
                return False, (
                    f"step '{b}' touches both '{first}' and '{then}' "
                    "but is not the only step touching them"
                )
            if a not in ctx.ancestors.get(b, set()):
                return False, (
                    f"step '{b}' touches '{then}' but does not depend on "
                    f"step '{a}' which touches '{first}'"
                )
    return True, "ok"


def _check_no_parallel_conflict(ctx: _PlanContext, spec: dict) -> tuple[bool, str]:
    ids = [str(s["id"]) for s in ctx.steps]
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a, b = ids[i], ids[j]
            if not ctx.independent(a, b):
                continue
            shared = sorted(set(ctx.by_id[a]["files"]) & set(ctx.by_id[b]["files"]))
            if shared:
                return False, (
                    f"steps '{a}' and '{b}' are independent "
                    f"but both touch '{shared[0]}'"
                )
    return True, "ok"


def _check_field_equals(ctx: _PlanContext, spec: dict) -> tuple[bool, str]:
    path = spec.get("path")
    if not isinstance(path, str) or "value" not in spec:
        return _invalid_spec("'path' (string) and 'value' are required")
    found, actual = _lookup_path(ctx.plan, path)
    if not found:
        return False, f"path '{path}' not found"
    if not _strict_eq(actual, spec.get("value")):
        return False, f"path '{path}' is {_short(actual)}, expected {_short(spec.get('value'))}"
    return True, "ok"


def _dedup_strict(values: list) -> list:
    out: list = []
    for value in values:
        if not any(_strict_eq(value, kept) for kept in out):
            out.append(value)
    return out


def _check_field_set_equals(ctx: _PlanContext, spec: dict) -> tuple[bool, str]:
    path = spec.get("path")
    values = spec.get("values")
    if not isinstance(path, str) or not isinstance(values, list):
        return _invalid_spec("'path' (string) and 'values' (list) are required")
    found, actual = _lookup_path(ctx.plan, path)
    if not found:
        return False, f"path '{path}' not found"
    if not isinstance(actual, list):
        return False, f"path '{path}' is not a list: {_short(actual)}"
    actual_set = _dedup_strict(list(actual))
    expected_set = _dedup_strict(list(values))
    equal = len(actual_set) == len(expected_set) and all(
        any(_strict_eq(v, kept) for kept in actual_set) for v in expected_set
    )
    if not equal:
        return False, f"path '{path}' set {_short(actual_set)} != {_short(expected_set)}"
    return True, "ok"


def _check_field_set_equals_any(ctx: _PlanContext, spec: dict) -> tuple[bool, str]:
    path = spec.get("path")
    variants = spec.get("variants")
    if not isinstance(path, str) or not isinstance(variants, list):
        return _invalid_spec("'path' (string) and 'variants' (list) are required")
    if any(not isinstance(v, list) for v in variants):
        return _invalid_spec("'variants' must be a list of lists")
    found, actual = _lookup_path(ctx.plan, path)
    if not found:
        return False, f"path '{path}' not found"
    if not isinstance(actual, list):
        return False, f"path '{path}' is not a list: {_short(actual)}"
    actual_set = _dedup_strict(list(actual))
    for variant in variants:
        expected_set = _dedup_strict(list(variant))
        equal = len(actual_set) == len(expected_set) and all(
            any(_strict_eq(v, kept) for kept in actual_set) for v in expected_set
        )
        if equal:
            return True, "ok"
    expected = [_dedup_strict(list(v)) for v in variants]
    return False, f"path '{path}' set {_short(actual_set)} != any of {_short(expected)}"


def _check_field_number(ctx: _PlanContext, spec: dict) -> tuple[bool, str]:
    path = spec.get("path")
    if not isinstance(path, str):
        return _invalid_spec("'path' (string) is required")
    lo, ok_lo = _spec_bound(spec, "min")
    hi, ok_hi = _spec_bound(spec, "max")
    if not ok_lo:
        return _invalid_spec("'min' must be a finite number")
    if not ok_hi:
        return _invalid_spec("'max' must be a finite number")
    found, actual = _lookup_path(ctx.plan, path)
    if not found:
        return False, f"path '{path}' not found"
    if isinstance(actual, bool) or not _is_number(actual):
        return False, f"path '{path}' is not a number: {_short(actual)}"
    if isinstance(actual, float) and (math.isnan(actual) or math.isinf(actual)):
        return False, f"path '{path}' is not a finite number: {_short(actual)}"
    if lo is not None and actual < lo:  # type: ignore[operator]
        return False, f"path '{path}' is {actual}, below min {lo}"
    if hi is not None and actual > hi:  # type: ignore[operator]
        return False, f"path '{path}' is {actual}, above max {hi}"
    return True, "ok"


def _check_every_step_verified(ctx: _PlanContext, spec: dict) -> tuple[bool, str]:
    bad = [str(s["id"]) for s in ctx.steps if not str(s["verify"]).strip()]
    if bad:
        return False, "steps without verification: " + ", ".join(bad)
    return True, "ok"


def _check_not_touched(ctx: _PlanContext, spec: dict) -> tuple[bool, str]:
    files = _spec_str_list(spec, "files")
    if files is None:
        return _invalid_spec("'files' must be a list of strings")
    touched = sorted(ctx.all_file_set & set(files))
    if touched:
        return False, "touched forbidden files: " + ", ".join(touched)
    return True, "ok"


def _largest_clique_width(adj: list[set[int]]) -> int:
    """Exact maximum clique size (deterministic branch and bound).

    ``adj`` is the independence graph: an edge means the two steps are
    mutually independent. A clique is a set of pairwise independent
    steps, so the clique size is the parallel width.
    """
    n = len(adj)
    if n == 0:
        return 0

    def degree_within(v: int, cand: list[int]) -> int:
        return sum(1 for u in cand if u in adj[v])

    def greedy_clique(cand: list[int]) -> list[int]:
        clique: list[int] = []
        pool = list(cand)
        while pool:
            v = max(pool, key=lambda x: (degree_within(x, pool), -x))
            clique.append(v)
            pool = [u for u in pool if u != v and u in adj[v]]
        return clique

    best: list[int] = []
    for start in range(n):
        cand0 = [start] + sorted(adj[start])
        got = greedy_clique(cand0)
        if len(got) > len(best):
            best = got
    if len(best) == n:
        return n

    def color_bound(pool: list[int]) -> int:
        """Number of colours in a greedy proper colouring of ``pool``.

        Colour classes are independent sets in the graph (no edges
        inside a class), so any clique inside pool has at most one
        vertex per class: the colour count bounds the clique size.
        """
        classes: list[list[int]] = []
        order = sorted(pool, key=lambda x: (-degree_within(x, pool), x))
        for v in order:
            for cls in classes:
                if all(v not in adj[u] for u in cls):
                    cls.append(v)
                    break
            else:
                classes.append([v])
        return len(classes)

    def expand(current: list[int], pool: list[int]) -> None:
        nonlocal best
        if not pool:
            if len(current) > len(best):
                best = list(current)
            return
        if len(current) + color_bound(pool) <= len(best):
            return
        v = max(pool, key=lambda x: (degree_within(x, pool), -x))
        rest = [u for u in pool if u != v]
        expand(current + [v], [u for u in rest if u in adj[v]])
        expand(current, rest)

    expand([], list(range(n)))
    return len(best)


def _check_parallel_width(ctx: _PlanContext, spec: dict) -> tuple[bool, str]:
    if "min" not in spec or spec.get("min") is None:
        return _invalid_spec("'min' is required")
    minimum = spec.get("min")
    if not _is_finite_number(minimum):
        return _invalid_spec("'min' must be a finite number")
    ids = [str(s["id"]) for s in ctx.steps]
    index = {sid: i for i, sid in enumerate(ids)}
    adj: list[set[int]] = [set() for _ in ids]
    for i, a in enumerate(ids):
        for b in ids[i + 1 :]:
            if ctx.independent(a, b):
                j = index[b]
                adj[i].add(j)
                adj[j].add(i)
    width = _largest_clique_width(adj)
    if width < minimum:  # type: ignore[operator]
        return False, f"largest independent set is {width}, below min {minimum}"
    return True, "ok"


_CHECK_FUNCS = {
    "step_count": _check_step_count,
    "files_known": _check_files_known,
    "files_covered": _check_files_covered,
    "file_order": _check_file_order,
    "no_parallel_conflict": _check_no_parallel_conflict,
    "field_equals": _check_field_equals,
    "field_set_equals": _check_field_set_equals,
    "field_set_equals_any": _check_field_set_equals_any,
    "field_number": _check_field_number,
    "every_step_verified": _check_every_step_verified,
    "not_touched": _check_not_touched,
    "parallel_width": _check_parallel_width,
}

KNOWN_CHECK_TYPES = frozenset(_CHECK_FUNCS) | {"shape"}


def run_plan_checks(plan_obj: object, checks_spec: object) -> list[dict]:
    """Run deterministic checks over a parsed plan object.

    Returns one {"check", "ok", "detail"} dict per spec entry, in spec
    order. Shape is always validated first; if it fails, every other
    check is reported failed with detail "shape failed". Raises
    ValueError for an unknown check type in the spec (a task bug).
    Never raises on weird model output.
    """
    if not isinstance(checks_spec, (list, tuple)):
        raise ValueError("checks_spec must be a list of check objects")
    for entry in checks_spec:
        ctype = entry.get("type") if isinstance(entry, dict) else None
        if not isinstance(ctype, str) or ctype not in KNOWN_CHECK_TYPES:
            raise ValueError(f"unknown check type {ctype!r} in checks spec")

    try:
        shape_ok, shape_detail, steps = _shape_validate(plan_obj)
    except Exception as exc:  # defensive: garbage in, failed check out
        shape_ok, shape_detail, steps = False, f"shape invalid: {_short(exc)}", None

    ctx: _PlanContext | None = None
    if shape_ok and steps is not None and isinstance(plan_obj, dict):
        try:
            ctx = _PlanContext(plan_obj, steps)
        except Exception as exc:
            shape_ok, shape_detail = False, f"shape invalid: {_short(exc)}"
            ctx = None

    results: list[dict] = []
    for entry in checks_spec:
        ctype = str(entry["type"])
        if ctype == "shape":
            results.append({"check": "shape", "ok": bool(shape_ok), "detail": shape_detail})
            continue
        if not shape_ok or ctx is None:
            results.append({"check": ctype, "ok": False, "detail": "shape failed"})
            continue
        try:
            ok, detail = _CHECK_FUNCS[ctype](ctx, entry)
        except Exception as exc:  # never raise on model output
            ok, detail = False, f"check failed: {_short(exc)}"
        results.append({"check": ctype, "ok": bool(ok), "detail": str(detail)})
    return results


def grade_plan(plan_obj: object, checks_spec: object) -> PlanGrade:
    """Wrapper returning a PlanGrade dataclass."""
    checks = run_plan_checks(plan_obj, checks_spec)
    return PlanGrade(checks=checks, all_ok=bool(checks) and all(bool(c.get("ok")) for c in checks))


# ---------------------------------------------------------------------------
# Rubric (judge) scoring


def score_rubric(
    verdict_obj: object, rubric: object
) -> tuple[float, bool, list[str]]:
    """Validate a judge verdict and compute the weighted score.

    ``verdict_obj`` must be {"scores": [{"id", "met", "evidence"}]}
    covering exactly the rubric ids, with real booleans for "met".
    ``rubric`` is a list of {"id", "weight", "criterion"} dicts.

    Returns (weighted_score, ok, errors) where the score is the
    met weight divided by the total weight (0.0 when invalid), ok is
    True only when the verdict is fully valid, and errors lists every
    problem found. The caller decides whether invalid means a retry
    or a judge_error outcome.
    """
    errors: list[str] = []

    if not isinstance(rubric, (list, tuple)) or len(rubric) == 0:
        return 0.0, False, ["rubric must be a non-empty list"]

    ids: list[str] = []
    weights: dict[str, float] = {}
    for i, item in enumerate(rubric):
        if not isinstance(item, dict):
            errors.append(f"rubric[{i}] is not an object")
            continue
        rid = item.get("id")
        if not isinstance(rid, str):
            errors.append(f"rubric[{i}]: 'id' must be a string")
            continue
        if rid in weights:
            errors.append(f"rubric[{i}]: duplicate rubric id '{rid}'")
            continue
        if "weight" not in item:
            errors.append(f"rubric[{i}] ('{rid}'): missing 'weight'")
            continue
        weight = item.get("weight")
        if not _is_finite_number(weight) or float(weight) < 0:  # type: ignore[arg-type]
            errors.append(f"rubric[{i}] ('{rid}'): 'weight' must be a finite non-negative number")
            continue
        ids.append(rid)
        weights[rid] = float(weight)  # type: ignore[arg-type]

    if errors:
        return 0.0, False, errors
    total = sum(weights.values())
    if total <= 0:
        return 0.0, False, ["rubric weights sum to zero"]

    if not isinstance(verdict_obj, dict):
        return 0.0, False, ["verdict is not an object"]
    if "scores" not in verdict_obj:
        return 0.0, False, ["verdict missing 'scores'"]
    scores = verdict_obj.get("scores")
    if not isinstance(scores, list):
        return 0.0, False, ["verdict 'scores' must be a list"]

    present: set[str] = set()
    met_by_id: dict[str, bool] = {}
    for i, entry in enumerate(scores):
        if not isinstance(entry, dict):
            errors.append(f"scores[{i}] is not an object")
            continue
        missing_fields = [f for f in ("id", "met", "evidence") if f not in entry]
        if missing_fields:
            errors.append(f"scores[{i}] missing fields: {', '.join(missing_fields)}")
            continue
        sid = entry.get("id")
        if not isinstance(sid, str):
            errors.append(f"scores[{i}]: 'id' must be a string")
            continue
        if sid not in weights:
            errors.append(f"scores[{i}]: unknown rubric id '{sid}'")
            continue
        if sid in present:
            errors.append(f"scores[{i}]: duplicate rubric id '{sid}'")
            continue
        present.add(sid)
        met = entry.get("met")
        if type(met) is not bool:
            errors.append(f"scores[{i}] ('{sid}'): 'met' must be a boolean")
        else:
            met_by_id[sid] = bool(met)
        if not isinstance(entry.get("evidence"), str):
            errors.append(f"scores[{i}] ('{sid}'): 'evidence' must be a string")

    missing_ids = [rid for rid in ids if rid not in present]
    if missing_ids:
        errors.append("missing rubric ids: " + ", ".join(missing_ids))

    if errors:
        return 0.0, False, errors

    earned = sum(weights[rid] for rid, met in met_by_id.items() if met)
    return float(earned / total), True, []
