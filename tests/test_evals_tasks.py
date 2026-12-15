"""Unit tests for evalkit.tasks, using temporary task folders."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))

from evalkit.tasks import (
    TaskError,
    TaskView,
    build_code_prompt,
    build_prompt,
    load_tasks,
    load_hidden_files,
    select_tasks,
    task_fingerprint,
    to_view,
)


def _write_plan_task(root: Path, tid="plan-demo", **overrides):
    folder = root / tid
    (folder / "solution").mkdir(parents=True, exist_ok=True)
    (folder / "solution" / "plan.json").write_text('{"steps": []}', encoding="utf-8")
    (folder / "solution" / "bad_plan.json").write_text('{"steps": []}', encoding="utf-8")
    data = {
        "id": tid,
        "kind": "plan",
        "category": "planning",
        "title": "Plan",
        "source": "example/repo.py",
        "prompt": "Plan it.",
        "checks": [{"type": "shape"}],
        "rubric": [{"id": "r1", "weight": 1, "criterion": "ok"}],
        "pass_score": 0.7,
    }
    data.update(overrides)
    (folder / "task.json").write_text(json.dumps(data), encoding="utf-8")
    return folder


def _write_task(root: Path, tid="code-demo", kind="code", **overrides):
    folder = root / tid
    (folder / "start").mkdir(parents=True, exist_ok=True)
    (folder / "hidden").mkdir(parents=True, exist_ok=True)
    (folder / "solution").mkdir(parents=True, exist_ok=True)
    data = {
        "id": tid,
        "kind": kind,
        "category": "execution",
        "title": "Demo",
        "source": "example/repo.py",
        "prompt": "Fix the function.",
        "answer_file": "mod.py",
    }
    data.update(overrides)
    (folder / "start" / "mod.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    (folder / "hidden" / "test_mod.py").write_text(
        "import unittest\nfrom mod import f\n\n\n"
        "class T(unittest.TestCase):\n    def test_f(self):\n        self.assertEqual(f(), 2)\n",
        encoding="utf-8",
    )
    (folder / "solution" / "mod.py").write_text("def f():\n    return 2\n", encoding="utf-8")
    (folder / "task.json").write_text(json.dumps(data), encoding="utf-8")
    return folder


class LoadTasksTests(unittest.TestCase):
    def test_valid_code_task_loads(self):
        with tempfile.TemporaryDirectory() as td:
            _write_task(Path(td))
            specs = load_tasks(td)
            self.assertEqual([s.id for s in specs], ["code-demo"])
            self.assertEqual(specs[0].answer_file, "mod.py")
            self.assertEqual(specs[0].kind, "code")

    def test_id_mismatch_error(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_task(root, tid="code-demo", id="other-id")
            with self.assertRaises(TaskError) as ctx:
                load_tasks(root)
            self.assertIn("code-demo", str(ctx.exception))
            self.assertIn("id", str(ctx.exception))

    def test_duplicate_id_error(self):
        # On a case-sensitive filesystem, id == folder name makes on-disk
        # duplicates impossible; on Windows a case variant ("Dup" vs "dup")
        # can collide. Patch iterdir to yield the same folder twice to
        # exercise the guard deterministically on every platform.
        import unittest.mock as mock

        import evalkit.tasks as tasks_mod

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            folder = _write_task(root, tid="dup")
            real_iterdir = Path.iterdir
            calls = {"n": 0}

            def fake_iterdir(self):
                calls["n"] += 1
                if calls["n"] == 1:
                    return iter([folder, folder])
                return real_iterdir(self)

            with mock.patch.object(Path, "iterdir", fake_iterdir):
                with self.assertRaises(TaskError) as ctx:
                    load_tasks(root)
            self.assertIn("duplicate", str(ctx.exception))

    def test_path_escape_error(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_task(root, answer_file="../outside.py")
            with self.assertRaises(TaskError) as ctx:
                load_tasks(root)
            self.assertIn("answer_file", str(ctx.exception))

    def test_absolute_path_escape_error(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_task(root, answer_file="C:/evil.py")
            with self.assertRaises(TaskError):
                load_tasks(root)

    def test_unknown_kind_error(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_task(root, kind="mystery")
            with self.assertRaises(TaskError) as ctx:
                load_tasks(root)
            self.assertIn("kind", str(ctx.exception))

    def test_missing_folder_error(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            folder = _write_task(root)
            (folder / "hidden").rename(folder / "hidden_gone")
            with self.assertRaises(TaskError) as ctx:
                load_tasks(root)
            self.assertIn("hidden", str(ctx.exception))

    def test_select_tasks(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_task(root, tid="a-task")
            _write_task(root, tid="b-task")
            specs = load_tasks(root)
            self.assertEqual(
                [s.id for s in select_tasks(specs, "a-task,b-task")],
                ["a-task", "b-task"],
            )
            self.assertEqual(len(select_tasks(specs, "execution")), 2)
            self.assertEqual(len(select_tasks(specs, "all")), 2)
            with self.assertRaises(TaskError):
                select_tasks(specs, "no-such-task")

    def test_unknown_check_type_error_at_load(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_plan_task(root, checks=[{"type": "bogus_check"}])
            with self.assertRaises(TaskError) as ctx:
                load_tasks(root)
            self.assertIn("bogus_check", str(ctx.exception))
            self.assertIn("checks[0]", str(ctx.exception))

    def test_invalid_check_parameter_error_at_load(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_plan_task(
                root,
                checks=[{"type": "step_count", "min": "three"}],
            )
            with self.assertRaises(TaskError) as ctx:
                load_tasks(root)
            self.assertIn("min", str(ctx.exception))

    def test_field_set_equals_any_validates_at_load(self):
        bad_specs = [
            {"type": "field_set_equals_any", "path": "unchanged_files"},
            {"type": "field_set_equals_any", "path": "unchanged_files", "variants": []},
            {"type": "field_set_equals_any", "path": "unchanged_files", "variants": [[]]},
            {"type": "field_set_equals_any", "path": "unchanged_files", "variants": [["a"], []]},
            {"type": "field_set_equals_any", "path": "unchanged_files", "variants": "x"},
            {"type": "field_set_equals_any", "path": "unchanged_files", "variants": ["x"]},
            {"type": "field_set_equals_any", "path": "unchanged_files", "variants": [[1]]},
            {"type": "field_set_equals_any", "path": "unchanged_files", "variants": [[""]]},
            {"type": "field_set_equals_any", "path": "", "variants": [["x"]]},
            {
                "type": "field_set_equals_any",
                "path": "unchanged_files",
                "variants": [["x"]],
                "bogus": 1,
            },
        ]
        for spec in bad_specs:
            with self.subTest(spec=spec):
                with tempfile.TemporaryDirectory() as td:
                    root = Path(td)
                    _write_plan_task(root, checks=[spec])
                    with self.assertRaises(TaskError) as ctx:
                        load_tasks(root)
                    self.assertIn("checks[0]", str(ctx.exception))
        # A well-formed spec loads fine.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_plan_task(
                root,
                checks=[
                    {
                        "type": "field_set_equals_any",
                        "path": "unchanged_files",
                        "variants": [["a"], ["a", "b"]],
                    }
                ],
            )
            specs = load_tasks(root)
            self.assertEqual(specs[0].checks[0]["type"], "field_set_equals_any")

    def test_field_number_min_greater_than_max_error_at_load(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_plan_task(
                root,
                checks=[{"type": "field_number", "path": "n", "min": 5, "max": 1}],
            )
            with self.assertRaises(TaskError) as ctx:
                load_tasks(root)
            self.assertIn("min", str(ctx.exception))
            self.assertIn("max", str(ctx.exception))

    def test_step_count_min_greater_than_max_error_at_load(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_plan_task(
                root,
                checks=[{"type": "step_count", "min": 5, "max": 1}],
            )
            with self.assertRaises(TaskError) as ctx:
                load_tasks(root)
            self.assertIn("min", str(ctx.exception))

    def test_unknown_check_key_error_at_load(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_plan_task(
                root,
                checks=[{"type": "step_count", "min": 1, "bogus": 2}],
            )
            with self.assertRaises(TaskError) as ctx:
                load_tasks(root)
            self.assertIn("bogus", str(ctx.exception))

    def test_duplicate_rubric_id_error_at_load(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_plan_task(
                root,
                rubric=[
                    {"id": "r1", "weight": 1, "criterion": "a"},
                    {"id": "r1", "weight": 1, "criterion": "b"},
                ],
            )
            with self.assertRaises(TaskError) as ctx:
                load_tasks(root)
            self.assertIn("duplicate", str(ctx.exception))

    def test_bad_rubric_weight_error_at_load(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_plan_task(
                root,
                rubric=[{"id": "r1", "weight": -1, "criterion": "a"}],
            )
            with self.assertRaises(TaskError) as ctx:
                load_tasks(root)
            self.assertIn("weight", str(ctx.exception))

    def test_hidden_without_tests_error(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            folder = _write_task(root)
            (folder / "hidden" / "test_mod.py").unlink()
            with self.assertRaises(TaskError) as ctx:
                load_tasks(root)
            self.assertIn("hidden", str(ctx.exception))

    def test_protected_must_exist_in_start(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_task(root, kind="tools", protected=["ghost.py"])
            with self.assertRaises(TaskError) as ctx:
                load_tasks(root)
            self.assertIn("protected", str(ctx.exception))

    def test_fingerprint_changes_with_hidden_file(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            folder = _write_task(root)
            before = task_fingerprint(folder)
            hidden = folder / "hidden" / "test_mod.py"
            hidden.write_text(hidden.read_text(encoding="utf-8") + "\n# tweak\n", encoding="utf-8")
            after = task_fingerprint(folder)
            self.assertNotEqual(before, after)


class PromptBuildingTests(unittest.TestCase):
    def test_build_code_prompt_contains_start_not_hidden(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            folder = _write_task(root)
            specs = load_tasks(root)
            view = to_view(specs[0])
            # Sanity: hidden marker must exist in hidden files but not prompt.
            hidden_content = load_hidden_files(specs[0])["test_mod.py"]
            self.assertIn("assertEqual", hidden_content)
            prompt = build_code_prompt(view)
            self.assertIn("return 1", prompt)  # start content present
            self.assertNotIn("return 2", prompt)  # solution content absent
            self.assertNotIn("assertEqual", prompt)  # hidden test absent
            self.assertIn("mod.py", prompt)
            self.assertIn("```python code block", prompt)

    def test_taskview_has_no_hidden_or_solution_access(self):
        view = TaskView(
            id="x", kind="code", category="execution", title="t",
            prompt="p", start_files={}, answer_file="a.py",
        )
        for attr in ("hidden", "solution", "folder", "checks", "rubric"):
            self.assertFalse(hasattr(view, attr), f"TaskView must not have {attr}")

    def test_build_prompt_dispatch(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_task(root)
            specs = load_tasks(root)
            view = to_view(specs[0])
            self.assertEqual(build_prompt(view), build_code_prompt(view))


if __name__ == "__main__":
    unittest.main()
