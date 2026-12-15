"""Unit tests for evalkit.graders: code, plan checks, rubric."""
import copy
import json
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))

from evalkit.graders import (
    grade_code,
    grade_plan,
    grade_tools_workspace,
    run_plan_checks,
    score_rubric,
)
from evalkit.tasks import load_tasks

_HIDDEN = (
    "import unittest\n"
    "from mod import f\n"
    "\n\n"
    "class TestF(unittest.TestCase):\n"
    "    def test_one(self):\n"
    "        self.assertEqual(f(), 2)\n"
)

# Visible test asserting the new behaviour (f() == 2 after the fix).
_VISIBLE_GOOD = (
    "import unittest\n"
    "from mod import f\n"
    "\n\n"
    "class TestVisible(unittest.TestCase):\n"
    "    def test_new_behaviour(self):\n"
    "        self.assertEqual(f(), 2)\n"
)

# Stale visible test asserting the old behaviour (f() == 1); a workspace
# that restores the start visible test unchanged fails this run.
_VISIBLE_STALE = (
    "import unittest\n"
    "from mod import f\n"
    "\n\n"
    "class TestVisible(unittest.TestCase):\n"
    "    def test_old_behaviour(self):\n"
    "        self.assertEqual(f(), 1)\n"
)


def _step(sid, files=(), deps=(), verify="run tests", title=None):
    return {
        "id": sid,
        "title": title if title is not None else f"Step {sid}",
        "files": list(files),
        "depends_on": list(deps),
        "verify": verify,
    }


def _plan(steps, **extra):
    plan = {"steps": steps}
    plan.update(extra)
    return plan


def _base_plan():
    return _plan(
        [
            _step("s1", ["a.py"], [], "run a tests"),
            _step("s2", ["b.py"], ["s1"], "run b tests"),
            _step("s3", ["c.py"], ["s1"], "run c tests"),
        ],
        meta={"owner": "team", "count": 3, "labels": ["x", "y"]},
    )


class GradeCodeTests(unittest.TestCase):
    def test_correct_code_passes(self):
        grade = grade_code(
            "mod.py",
            {"mod.py": "def f():\n    return 1\n"},
            {"mod.py": "def f():\n    return 2\n"},
            {"test_mod.py": _HIDDEN},
        )
        self.assertTrue(grade.ok, grade.output)
        self.assertEqual(grade.reason, "pass")
        self.assertEqual(grade.tests_run, 1)

    def test_wrong_code_fails(self):
        grade = grade_code(
            "mod.py",
            {"mod.py": "def f():\n    return 1\n"},
            {"mod.py": "def f():\n    return 99\n"},
            {"test_mod.py": _HIDDEN},
        )
        self.assertFalse(grade.ok)

    def test_missing_answer_falls_back_to_start_and_fails(self):
        grade = grade_code(
            "mod.py",
            {"mod.py": "def f():\n    return 1\n"},
            {},
            {"test_mod.py": _HIDDEN},
        )
        self.assertFalse(grade.ok)

    def test_tools_workspace_ok_and_protected(self):
        start = {"mod.py": "def f():\n    return 1\n", "cfg.py": "X = 1\n"}
        hidden = {"test_mod.py": _HIDDEN}
        good = grade_tools_workspace(
            start,
            {"mod.py": "def f():\n    return 2\n", "cfg.py": "X = 1\n"},
            hidden,
            protected=["cfg.py"],
        )
        self.assertTrue(good.ok, good.output)

        bad = grade_tools_workspace(
            start,
            {"mod.py": "def f():\n    return 2\n", "cfg.py": "X = 2\n"},
            hidden,
            protected=["cfg.py"],
        )
        self.assertFalse(bad.ok)
        self.assertEqual(bad.reason, "protected_changed")

    def test_tools_visible_stale_fails_after_hidden_pass(self):
        # Hidden behaviour is correct (f() == 2) but the visible test
        # still asserts the old behaviour: the grade must fail with
        # "visible_tests_failed", not pass on the hidden run alone.
        start = {
            "mod.py": "def f():\n    return 1\n",
            "test_mod.py": _VISIBLE_STALE,
        }
        workspace = {
            "mod.py": "def f():\n    return 2\n",
            "test_mod.py": _VISIBLE_STALE,
        }
        grade = grade_tools_workspace(start, workspace, {"test_hidden.py": _HIDDEN})
        self.assertFalse(grade.ok)
        self.assertEqual(grade.reason, "visible_tests_failed")
        self.assertIn("visible tests failed:", grade.output)

    def test_tools_visible_updated_passes(self):
        start = {
            "mod.py": "def f():\n    return 1\n",
            "test_mod.py": _VISIBLE_STALE,
        }
        workspace = {
            "mod.py": "def f():\n    return 2\n",
            "test_mod.py": _VISIBLE_GOOD,
        }
        grade = grade_tools_workspace(start, workspace, {"test_hidden.py": _HIDDEN})
        self.assertTrue(grade.ok, grade.output)
        self.assertEqual(grade.reason, "pass")

    def test_tools_hidden_failure_keeps_hidden_reason(self):
        # Hidden fails: the hidden reason/output wins and the visible
        # run (which would pass here) is never graded.
        start = {
            "mod.py": "def f():\n    return 1\n",
            "test_mod.py": _VISIBLE_STALE,
        }
        workspace = {
            "mod.py": "def f():\n    return 99\n",
            "test_mod.py": _VISIBLE_STALE,
        }
        grade = grade_tools_workspace(start, workspace, {"test_hidden.py": _HIDDEN})
        self.assertFalse(grade.ok)
        self.assertEqual(grade.reason, "test_failures")
        self.assertNotIn("visible tests failed:", grade.output)

    def test_tools_no_visible_files_passes_on_hidden(self):
        # No visible test file in the workspace: skip the visible run.
        start = {"mod.py": "def f():\n    return 1\n"}
        workspace = {"mod.py": "def f():\n    return 2\n"}
        grade = grade_tools_workspace(start, workspace, {"test_hidden.py": _HIDDEN})
        self.assertTrue(grade.ok, grade.output)
        self.assertEqual(grade.reason, "pass")

    def test_tools_visible_excludes_hidden_relpath(self):
        # A test file whose relpath is also a hidden file is graded as
        # hidden only; it must not be re-run (and fail) as "visible".
        start = {"mod.py": "def f():\n    return 1\n"}
        workspace = {
            "mod.py": "def f():\n    return 2\n",
            "test_mod.py": _VISIBLE_STALE,
        }
        grade = grade_tools_workspace(
            start, workspace, {"test_mod.py": _HIDDEN}
        )
        self.assertTrue(grade.ok, grade.output)
        self.assertEqual(grade.reason, "pass")


class PlanShapeTests(unittest.TestCase):
    def _codes(self, plan):
        return {c["check"]: c for c in run_plan_checks(plan, [{"type": "shape"}] + _all_specs())}

    def test_valid_shape(self):
        results = run_plan_checks(_base_plan(), [{"type": "shape"}])
        self.assertTrue(results[0]["ok"], results[0]["detail"])

    def test_shape_failures_reported_not_crashed(self):
        cases = {
            "not an object": None,
            "a list": [1, 2],
            "missing steps": {"other": 1},
            "steps not list": {"steps": 5},
            "empty steps": {"steps": []},
            "step not object": _plan(["nope"]),
            "missing field": _plan([{"id": "s1", "title": "t", "files": [], "depends_on": []}]),
            "id not string": _plan([_step(3, ["a.py"])]),
            "title not string": _plan([_step("s1", ["a.py"], title=4)]),
            "files not list of str": _plan([_step("s1", [1])]),
            "depends_on not list of str": _plan([_step("s1", ["a.py"], [2])]),
            "verify not string": _plan([_step("s1", ["a.py"], verify=None)]),
            "duplicate ids": _plan([_step("s1", ["a.py"]), _step("s1", ["b.py"])]),
            "dangling dep": _plan([_step("s1", ["a.py"], ["ghost"])]),
            "cycle": _plan([_step("s1", [], ["s2"]), _step("s2", [], ["s1"])]),
            "self cycle": _plan([_step("s1", [], ["s1"])]),
            "41 steps": _plan([_step(f"s{i}", []) for i in range(41)]),
        }
        for name, plan in cases.items():
            with self.subTest(name=name):
                results = run_plan_checks(plan, [{"type": "shape"}] + _all_specs())
                shape = results[0]
                self.assertFalse(shape["ok"], f"{name}: {shape}")
                self.assertTrue(shape["detail"])
                for other in results[1:]:
                    self.assertFalse(other["ok"], f"{name}: {other}")
                    self.assertEqual(other["detail"], "shape failed")

    def test_40_steps_ok(self):
        plan = _plan([_step(f"s{i}", []) for i in range(40)])
        results = run_plan_checks(plan, [{"type": "shape"}])
        self.assertTrue(results[0]["ok"], results[0]["detail"])

    def test_extra_fields_allowed(self):
        plan = _base_plan()
        plan["steps"][0]["notes"] = {"free": True}
        plan["extra"] = [1, 2]
        results = run_plan_checks(plan, [{"type": "shape"}])
        self.assertTrue(results[0]["ok"], results[0]["detail"])


def _all_specs():
    return [
        {"type": "step_count", "min": 1, "max": 10},
        {"type": "files_known", "allowed": ["a.py", "b.py", "c.py"]},
        {"type": "files_covered", "required": ["a.py"]},
        {"type": "file_order", "first": "a.py", "then": "b.py"},
        {"type": "no_parallel_conflict"},
        {"type": "field_equals", "path": "meta.owner", "value": "team"},
        {"type": "field_set_equals", "path": "meta.labels", "values": ["y", "x"]},
        {
            "type": "field_set_equals_any",
            "path": "meta.labels",
            "variants": [["x", "y"], ["x"]],
        },
        {"type": "field_number", "path": "meta.count", "min": 1, "max": 5},
        {"type": "every_step_verified"},
        {"type": "not_touched", "files": ["zzz.py"]},
        {"type": "parallel_width", "min": 2},
    ]


class PlanCheckTests(unittest.TestCase):
    def _by_type(self, plan, specs=None):
        results = run_plan_checks(plan, specs or _all_specs())
        return {c["check"]: c for c in results}

    def test_base_plan_all_ok(self):
        got = self._by_type(_base_plan(), [{"type": "shape"}] + _all_specs())
        for check, result in got.items():
            self.assertTrue(result["ok"], f"{check}: {result['detail']}")

    def test_grade_plan_wrapper(self):
        grade = grade_plan(_base_plan(), [{"type": "shape"}] + _all_specs())
        self.assertTrue(grade.all_ok)
        self.assertTrue(grade.ok)

    def test_grade_plan_empty_checks_not_all_ok(self):
        grade = grade_plan(_base_plan(), [])
        self.assertEqual(grade.checks, [])
        self.assertFalse(grade.all_ok)
        self.assertFalse(grade.ok)

    def test_step_count_wrong(self):
        plan = _plan([_step("s1", ["a.py"])])
        got = self._by_type(plan, [{"type": "step_count", "min": 2, "max": 9}])
        self.assertFalse(got["step_count"]["ok"])
        got = self._by_type(plan, [{"type": "step_count", "min": 0, "max": 0}])
        self.assertFalse(got["step_count"]["ok"])

    def test_files_known_wrong(self):
        plan = _plan([_step("s1", ["a.py", "mystery.py"])])
        got = self._by_type(plan, [{"type": "files_known", "allowed": ["a.py"]}])
        self.assertFalse(got["files_known"]["ok"])
        self.assertIn("mystery.py", got["files_known"]["detail"])

    def test_files_covered_wrong(self):
        plan = _plan([_step("s1", ["a.py"])])
        got = self._by_type(plan, [{"type": "files_covered", "required": ["a.py", "b.py"]}])
        self.assertFalse(got["files_covered"]["ok"])

    def test_file_order_right_and_wrong(self):
        # direct dependency ok
        got = self._by_type(_base_plan(), [{"type": "file_order", "first": "a.py", "then": "b.py"}])
        self.assertTrue(got["file_order"]["ok"], got["file_order"])
        # transitive: a -> mid -> then
        plan = _plan([
            _step("s1", ["a.py"]),
            _step("s2", ["m.py"], ["s1"]),
            _step("s3", ["b.py"], ["s2"]),
        ])
        got = self._by_type(plan, [{"type": "file_order", "first": "a.py", "then": "b.py"}])
        self.assertTrue(got["file_order"]["ok"], got["file_order"])
        # independent: fails
        plan = _plan([_step("s1", ["a.py"]), _step("s2", ["b.py"])])
        got = self._by_type(plan, [{"type": "file_order", "first": "a.py", "then": "b.py"}])
        self.assertFalse(got["file_order"]["ok"])
        # missing files fail
        got = self._by_type(plan, [{"type": "file_order", "first": "a.py", "then": "q.py"}])
        self.assertFalse(got["file_order"]["ok"])

    def test_file_order_both_touch_rule(self):
        # Single step touching both files: ok.
        plan = _plan([_step("s1", ["a.py", "b.py"])])
        got = self._by_type(plan, [{"type": "file_order", "first": "a.py", "then": "b.py"}])
        self.assertTrue(got["file_order"]["ok"], got["file_order"])
        # A both-touch step plus another step touching one of them: fail.
        plan = _plan([
            _step("s1", ["a.py", "b.py"]),
            _step("s2", ["a.py"], ["s1"]),
        ])
        got = self._by_type(plan, [{"type": "file_order", "first": "a.py", "then": "b.py"}])
        self.assertFalse(got["file_order"]["ok"], got["file_order"])

    def test_file_order_any_first_allows_a_later_reread(self):
        check = {"type": "file_order", "first": "a.py", "then": "b.py"}
        relaxed = dict(check, any_first=True)
        plan = _plan([
            _step("s1", ["a.py"]),
            _step("s2", ["b.py"], ["s1"]),
            _step("s3", ["a.py", "b.py"], ["s2"]),
        ])
        self.assertFalse(self._by_type(plan, [check])["file_order"]["ok"])
        self.assertTrue(self._by_type(plan, [relaxed])["file_order"]["ok"])
        # 'then' before any reading of 'first' still fails.
        plan = _plan([_step("s1", ["b.py"]), _step("s2", ["a.py"], ["s1"])])
        self.assertFalse(self._by_type(plan, [relaxed])["file_order"]["ok"])

    def test_no_parallel_conflict_wrong(self):
        # Independent steps sharing a file fail; dependent ones pass.
        plan = _plan([_step("s1", ["a.py"]), _step("s2", ["a.py"])])
        got = self._by_type(plan, [{"type": "no_parallel_conflict"}])
        self.assertFalse(got["no_parallel_conflict"]["ok"])
        plan = _plan([_step("s1", ["a.py"]), _step("s2", ["a.py"], ["s1"])])
        got = self._by_type(plan, [{"type": "no_parallel_conflict"}])
        self.assertTrue(got["no_parallel_conflict"]["ok"], got["no_parallel_conflict"])

    def test_field_equals(self):
        got = self._by_type(_base_plan(), [{"type": "field_equals", "path": "meta.owner", "value": "team"}])
        self.assertTrue(got["field_equals"]["ok"])
        got = self._by_type(_base_plan(), [{"type": "field_equals", "path": "meta.owner", "value": "other"}])
        self.assertFalse(got["field_equals"]["ok"])
        got = self._by_type(_base_plan(), [{"type": "field_equals", "path": "meta.nope", "value": 1}])
        self.assertFalse(got["field_equals"]["ok"])
        # bool is not int
        plan = _plan([_step("s1", ["a.py"])], flag=True)
        got = self._by_type(plan, [{"type": "field_equals", "path": "flag", "value": 1}])
        self.assertFalse(got["field_equals"]["ok"])

    def test_field_set_equals(self):
        got = self._by_type(_base_plan(), [{"type": "field_set_equals", "path": "meta.labels", "values": ["y", "x"]}])
        self.assertTrue(got["field_set_equals"]["ok"], got["field_set_equals"])
        got = self._by_type(_base_plan(), [{"type": "field_set_equals", "path": "meta.labels", "values": ["x"]}])
        self.assertFalse(got["field_set_equals"]["ok"])
        got = self._by_type(_base_plan(), [{"type": "field_set_equals", "path": "meta.labels", "values": ["x", "z"]}])
        self.assertFalse(got["field_set_equals"]["ok"])

    def test_field_set_equals_any(self):
        spec = {
            "type": "field_set_equals_any",
            "path": "meta.labels",
            "variants": [["x", "y"], ["x", "y", "z"]],
        }
        got = self._by_type(_base_plan(), [spec])
        self.assertTrue(got["field_set_equals_any"]["ok"], got["field_set_equals_any"])
        got = self._by_type(_base_plan(), [{**spec, "variants": [["x", "y", "z"], ["x"]]}])
        self.assertFalse(got["field_set_equals_any"]["ok"])
        # Order and duplicates in the plan do not matter.
        plan = _plan([_step("s1", ["a.py"])], meta={"labels": ["y", "x", "y"]})
        got = self._by_type(plan, [spec])
        self.assertTrue(got["field_set_equals_any"]["ok"], got["field_set_equals_any"])
        # Missing path and non-list value fail without raising.
        got = self._by_type(_base_plan(), [{**spec, "path": "meta.nope"}])
        self.assertFalse(got["field_set_equals_any"]["ok"])
        plan = _plan([_step("s1", ["a.py"])], meta={"labels": "x"})
        got = self._by_type(plan, [spec])
        self.assertFalse(got["field_set_equals_any"]["ok"])
        # Malformed spec reports invalid, does not raise.
        for bad in (
            {"type": "field_set_equals_any", "path": "meta.labels"},
            {"type": "field_set_equals_any", "path": 1, "variants": [["x"]]},
            {"type": "field_set_equals_any", "path": "meta.labels", "variants": "x"},
            {"type": "field_set_equals_any", "path": "meta.labels", "variants": ["x"]},
        ):
            got = self._by_type(_base_plan(), [bad])
            self.assertFalse(got["field_set_equals_any"]["ok"], bad)
            self.assertIn("invalid check spec", got["field_set_equals_any"]["detail"])

    def test_field_number(self):
        plan = _plan([_step("s1", ["a.py"])], n=5)
        got = self._by_type(plan, [{"type": "field_number", "path": "n", "min": 1, "max": 10}])
        self.assertTrue(got["field_number"]["ok"])
        got = self._by_type(plan, [{"type": "field_number", "path": "n", "min": 6}])
        self.assertFalse(got["field_number"]["ok"])
        got = self._by_type(plan, [{"type": "field_number", "path": "n", "max": 4}])
        self.assertFalse(got["field_number"]["ok"])

    def test_every_step_verified_wrong(self):
        plan = _plan([_step("s1", ["a.py"], verify=""), _step("s2", ["b.py"], ["s1"], "  ")])
        got = self._by_type(plan, [{"type": "every_step_verified"}])
        self.assertFalse(got["every_step_verified"]["ok"])
        self.assertIn("s1", got["every_step_verified"]["detail"])

    def test_not_touched_wrong(self):
        plan = _plan([_step("s1", ["a.py", "secret.txt"])])
        got = self._by_type(plan, [{"type": "not_touched", "files": ["secret.txt"]}])
        self.assertFalse(got["not_touched"]["ok"])

    def test_parallel_width(self):
        # three independent steps: width 3
        plan = _plan([_step("s1", ["a.py"]), _step("s2", ["b.py"]), _step("s3", ["c.py"])])
        got = self._by_type(plan, [{"type": "parallel_width", "min": 3}])
        self.assertTrue(got["parallel_width"]["ok"], got["parallel_width"])
        got = self._by_type(plan, [{"type": "parallel_width", "min": 4}])
        self.assertFalse(got["parallel_width"]["ok"])
        # chain: width 1
        plan = _plan([
            _step("s1", ["a.py"]),
            _step("s2", ["b.py"], ["s1"]),
            _step("s3", ["c.py"], ["s2"]),
        ])
        got = self._by_type(plan, [{"type": "parallel_width", "min": 2}])
        self.assertFalse(got["parallel_width"]["ok"])
        # diamond: middle pair independent -> width 2
        plan = _plan([
            _step("s1", ["a.py"]),
            _step("s2", ["b.py"], ["s1"]),
            _step("s3", ["c.py"], ["s1"]),
            _step("s4", ["d.py"], ["s2", "s3"]),
        ])
        got = self._by_type(plan, [{"type": "parallel_width", "min": 2}])
        self.assertTrue(got["parallel_width"]["ok"], got["parallel_width"])
        got = self._by_type(plan, [{"type": "parallel_width", "min": 3}])
        self.assertFalse(got["parallel_width"]["ok"])

    def test_unknown_check_type_raises(self):
        with self.assertRaises(ValueError):
            run_plan_checks(_base_plan(), [{"type": "bogus_check"}])
        with self.assertRaises(ValueError):
            run_plan_checks(_base_plan(), [{"notype": 1}])
        with self.assertRaises(ValueError):
            run_plan_checks(_base_plan(), "shape")

    def test_garbage_never_raises(self):
        garbage_plans = [
            None,
            42,
            "text",
            [],
            {"steps": None},
            {"steps": [None, 1, "x", []]},
            _plan([_step("s1", [None, 3])]),
            _plan([_step("s1", ["a.py"])], meta={"n": float("nan")}),
            _plan([_step("s1", ["a.py"])], meta={"n": True}),
            _plan([_step("s1", ["a.py"])], meta=None),
        ]
        for plan in garbage_plans:
            with self.subTest(plan=repr(plan)[:60]):
                results = run_plan_checks(plan, [{"type": "shape"}] + _all_specs())
                self.assertIsInstance(results, list)
                self.assertFalse(all(c["ok"] for c in results), results)

    def test_nan_and_bool_fail_number_checks_without_raising(self):
        specs = [
            {"type": "shape"},
            {"type": "field_number", "path": "meta.n", "min": 0, "max": 10},
            {"type": "field_equals", "path": "meta.n", "value": float("nan")},
        ]
        for value in (float("nan"), float("inf"), True, "5", [5], {"x": 1}, None):
            plan = _plan([_step("s1", ["a.py"])], meta={"n": value})
            with self.subTest(value=repr(value)):
                results = run_plan_checks(plan, specs)
                by = {c["check"]: c for c in results}
                self.assertTrue(by["shape"]["ok"], by["shape"])
                self.assertFalse(by["field_number"]["ok"], by["field_number"])
                self.assertFalse(by["field_equals"]["ok"], by["field_equals"])

    def test_nested_lookup_paths(self):
        plan = _plan([_step("s1", ["a.py"])], deep={"a": {"b": [10, 20]}})
        got = self._by_type(plan, [{"type": "field_number", "path": "deep.a.b.1", "min": 15, "max": 25}])
        self.assertTrue(got["field_number"]["ok"], got["field_number"])
        got = self._by_type(plan, [{"type": "field_equals", "path": "deep.a.b.9", "value": 20}])
        self.assertFalse(got["field_equals"]["ok"])


class PlanAliasEndpointRealTaskTests(unittest.TestCase):
    """The shipped plan-alias-endpoint checks accept both prompt variants.

    The prompt allows either a CHANGELOG step (CHANGELOG.md touched, so
    unchanged_files omits it) or listing CHANGELOG.md unchanged (no
    CHANGELOG step). The positive variants are built by mutating copies
    of the reference plan; no extra fixture file is needed because the
    canned client reads only solution/plan.json and bad_plan.json.
    """

    def _spec_and_plans(self):
        root = Path(__file__).resolve().parent.parent / "evals" / "tasks"
        specs = {s.id: s for s in load_tasks(root)}
        spec = specs["plan-alias-endpoint"]
        solution = spec.folder / "solution"
        reference = json.loads((solution / "plan.json").read_text(encoding="utf-8"))
        bad = json.loads((solution / "bad_plan.json").read_text(encoding="utf-8"))
        return spec, reference, bad

    def _assert_all_ok(self, spec, plan, label):
        results = run_plan_checks(plan, list(spec.checks))
        failed = [r for r in results if not r["ok"]]
        self.assertEqual(failed, [], f"{label}: {failed}")

    def test_reference_plan_passes_all_checks(self):
        spec, reference, _bad = self._spec_and_plans()
        self._assert_all_ok(spec, reference, "reference")

    def test_generated_files_in_the_generator_step_pass(self):
        spec, reference, _bad = self._spec_and_plans()
        plan = copy.deepcopy(reference)
        step = next(s for s in plan["steps"] if s["id"] == "generator")
        step["files"] += ["routing.json", "config.yaml"]
        self._assert_all_ok(spec, plan, "generated-files-listed")

    def test_changelog_listed_unchanged_variant_passes(self):
        spec, reference, _bad = self._spec_and_plans()
        # Variant 2: no CHANGELOG step, CHANGELOG.md listed unchanged.
        plan = copy.deepcopy(reference)
        self.assertIn("profiles.yaml", plan["unchanged_files"])
        self.assertIn("calls_log.py", plan["unchanged_files"])
        plan["unchanged_files"] = sorted(plan["unchanged_files"] + ["CHANGELOG.md"])
        self._assert_all_ok(spec, plan, "changelog-unchanged")

    def test_changelog_step_variant_passes(self):
        spec, reference, _bad = self._spec_and_plans()
        # Variant 1 plus an explicit CHANGELOG step; unchanged_files
        # stays [profiles.yaml, calls_log.py] (already the reference).
        plan = copy.deepcopy(reference)
        self.assertEqual(plan["unchanged_files"], ["profiles.yaml", "calls_log.py"])
        plan["steps"].append(
            {
                "id": "changelog",
                "title": "Add the Unreleased line to CHANGELOG.md",
                "files": ["CHANGELOG.md"],
                "depends_on": ["docs"],
                "verify": "read the Unreleased section; the line describes the endpoint",
            }
        )
        self._assert_all_ok(spec, plan, "changelog-step")

    def test_bad_plan_fails_at_least_one_check(self):
        spec, _reference, bad = self._spec_and_plans()
        results = run_plan_checks(bad, list(spec.checks))
        self.assertTrue(
            any(not r["ok"] for r in results),
            f"bad plan unexpectedly passes: {results}",
        )

    def test_wrong_unchanged_set_still_fails(self):
        spec, reference, _bad = self._spec_and_plans()
        # Omitting calls_log.py is not one of the two accepted sets.
        plan = copy.deepcopy(reference)
        plan["unchanged_files"] = ["profiles.yaml"]
        results = run_plan_checks(plan, list(spec.checks))
        by_type = {r["check"]: r for r in results}
        self.assertFalse(by_type["field_set_equals_any"]["ok"])
        # Neither is an extra invented file.
        plan = copy.deepcopy(reference)
        plan["unchanged_files"] = ["profiles.yaml", "calls_log.py", "README.md"]
        results = run_plan_checks(plan, list(spec.checks))
        by_type = {r["check"]: r for r in results}
        self.assertFalse(by_type["field_set_equals_any"]["ok"])


_RUBRIC = (
    {"id": "r1", "weight": 2, "criterion": "first"},
    {"id": "r2", "weight": 1, "criterion": "second"},
)


class ScoreRubricTests(unittest.TestCase):
    def test_all_met(self):
        verdict = {"scores": [
            {"id": "r1", "met": True, "evidence": "yes"},
            {"id": "r2", "met": True, "evidence": "yes"},
        ]}
        score, ok, errors = score_rubric(verdict, _RUBRIC)
        self.assertTrue(ok, errors)
        self.assertEqual(score, 1.0)
        self.assertEqual(errors, [])

    def test_partial_met(self):
        verdict = {"scores": [
            {"id": "r1", "met": True, "evidence": "yes"},
            {"id": "r2", "met": False, "evidence": "no"},
        ]}
        score, ok, errors = score_rubric(verdict, _RUBRIC)
        self.assertTrue(ok, errors)
        self.assertAlmostEqual(score, 2 / 3)

    def test_invalid_cases(self):
        cases = [
            None,
            [],
            {},
            {"scores": "nope"},
            {"scores": [{"id": "r1", "met": True, "evidence": "x"}]},  # missing r2
            {"scores": [
                {"id": "r1", "met": 1, "evidence": "x"},
                {"id": "r2", "met": True, "evidence": "y"},
            ]},  # int is not bool
            {"scores": [
                {"id": "r1", "met": True, "evidence": "x"},
                {"id": "r1", "met": True, "evidence": "x"},
                {"id": "r2", "met": True, "evidence": "y"},
            ]},  # duplicate
            {"scores": [
                {"id": "r1", "met": True, "evidence": "x"},
                {"id": "r2", "met": True, "evidence": "y"},
                {"id": "rX", "met": True, "evidence": "z"},
            ]},  # unknown id
            {"scores": [
                {"id": "r1", "met": True},
                {"id": "r2", "met": True, "evidence": "y"},
            ]},  # missing evidence
            {"scores": [
                {"id": "r1", "met": True, "evidence": 5},
                {"id": "r2", "met": True, "evidence": "y"},
            ]},  # evidence not string
            {"scores": ["nope"]},
        ]
        for verdict in cases:
            with self.subTest(verdict=repr(verdict)[:70]):
                score, ok, errors = score_rubric(verdict, _RUBRIC)
                self.assertFalse(ok)
                self.assertEqual(score, 0.0)
                self.assertTrue(errors)


if __name__ == "__main__":
    unittest.main()
