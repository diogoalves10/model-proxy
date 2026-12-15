"""Unit tests for evalkit.sandbox. Each test spawns a real subprocess."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))

from evalkit.sandbox import count_expected_tests, run_hidden_tests

_HIDDEN_OK = (
    "import unittest\n"
    "from mod import f\n"
    "\n\n"
    "class TestF(unittest.TestCase):\n"
    "    def test_one(self):\n"
    "        self.assertEqual(f(), 2)\n"
)


class CountExpectedTestsTests(unittest.TestCase):
    def test_counts_class_methods(self):
        # Loader semantics: only unittest.TestCase subclasses run their
        # test* methods. Plain helpers run 0, module-level functions run 0.
        src = (
            "import unittest\n\n\n"
            "class Helper:\n"
            "    def test_helper(self): pass\n"
            "\n\n"
            "def test_module_level(): pass\n"
            "\n\n"
            "class TestReal(unittest.TestCase):\n"
            "    def test_a(self): pass\n"
            "    def test_b(self): pass\n"
            "    def helper(self): pass\n"
        )
        # Only TestReal counts: 2 (helper excluded, module-level excluded).
        self.assertEqual(count_expected_tests({"test_x.py": src}), 2)

    def test_inherited_methods_count_per_class(self):
        # Base runs test_a; Sub runs test_a (inherited) + test_b -> 3.
        src = (
            "import unittest\n\n\n"
            "class Base(unittest.TestCase):\n"
            "    def test_a(self): pass\n\n\n"
            "class Sub(Base):\n"
            "    def test_b(self): pass\n"
        )
        self.assertEqual(count_expected_tests({"test_x.py": src}), 3)

    def test_override_counts_once_per_class(self):
        src = (
            "import unittest\n\n\n"
            "class Base(unittest.TestCase):\n"
            "    def test_a(self): pass\n"
            "    def test_b(self): pass\n\n\n"
            "class Sub(Base):\n"
            "    def test_a(self): pass\n"
            "    def test_c(self): pass\n"
        )
        # Base: {a, b} = 2; Sub: {a, b, c} = 3 (override of a counts once).
        self.assertEqual(count_expected_tests({"test_x.py": src}), 5)

    def test_from_unittest_import_testcase(self):
        src = (
            "from unittest import TestCase\n\n\n"
            "class T(TestCase):\n"
            "    def test_one(self): pass\n"
        )
        self.assertEqual(count_expected_tests({"test_x.py": src}), 1)

    def test_cross_file_base_resolves(self):
        helpers = (
            "import unittest\n\n\n"
            "class Base(unittest.TestCase):\n"
            "    def test_a(self): pass\n"
        )
        test_src = (
            "from helpers import Base\n\n\n"
            "class Sub(Base):\n"
            "    def test_b(self): pass\n"
        )
        files = {"helpers.py": helpers, "test_x.py": test_src}
        # Base: {test_a} = 1; Sub: {test_a, test_b} = 2 -> 3.
        self.assertEqual(count_expected_tests(files), 3)

    def test_unknown_imported_base_is_runnable(self):
        # Preserved approximation: base imported from (model) code that
        # is not in the registry -> class still counts its own tests.
        src = (
            "from mod import SomeBase\n\n\n"
            "class T(SomeBase):\n"
            "    def test_one(self): pass\n"
        )
        self.assertEqual(count_expected_tests({"test_x.py": src}), 1)

    def test_lambda_assignment_counts(self):
        src = (
            "import unittest\n\n\n"
            "class T(unittest.TestCase):\n"
            "    test_lam = lambda self: None\n"
            "    def test_def(self): pass\n"
        )
        self.assertEqual(count_expected_tests({"test_x.py": src}), 2)

    def test_nested_class_ignored(self):
        src = (
            "import unittest\n\n\n"
            "class Outer(unittest.TestCase):\n"
            "    class Inner(unittest.TestCase):\n"
            "        def test_inner(self): pass\n"
        )
        # Loader only scans module-level classes; Outer itself has no
        # test* methods, Inner is nested -> 0.
        self.assertEqual(count_expected_tests({"test_x.py": src}), 0)

    def test_syntax_error_contributes_zero(self):
        self.assertEqual(count_expected_tests({"test_x.py": "class Broken(:"}), 0)

    def test_empty(self):
        self.assertEqual(count_expected_tests({}), 0)


class RunHiddenTestsTests(unittest.TestCase):
    def test_passing_model_code(self):
        result = run_hidden_tests(
            {"mod.py": "def f():\n    return 1\n"},
            {"mod.py": "def f():\n    return 2\n"},
            {"test_mod.py": _HIDDEN_OK},
            timeout=30.0,
        )
        self.assertTrue(result.passed, result.output)
        self.assertEqual(result.reason, "pass")
        self.assertEqual(result.tests_run, 1)
        self.assertEqual(result.expected, 1)
        self.assertEqual(result.failures, 0)
        self.assertEqual(result.errors, 0)

    def test_failing_code(self):
        result = run_hidden_tests(
            {},
            {"mod.py": "def f():\n    return 99\n"},
            {"test_mod.py": _HIDDEN_OK},
            timeout=30.0,
        )
        self.assertFalse(result.passed)
        self.assertEqual(result.failures, 1)
        self.assertEqual(result.tests_run, 1)

    def test_sys_exit_at_import_is_wrong(self):
        result = run_hidden_tests(
            {},
            {"mod.py": "import sys\nsys.exit(0)\n\ndef f():\n    return 2\n"},
            {"test_mod.py": _HIDDEN_OK},
            timeout=30.0,
        )
        # sys.exit(0) during module load is recorded by unittest as an
        # import error, so either there is no result file or errors
        # >= 1; in both cases exit code 0 must NOT be treated as pass.
        self.assertFalse(result.passed)
        self.assertTrue(
            result.reason == "no_result" or result.errors >= 1,
            f"unexpected result: {result}",
        )

    def test_os_exit_at_import_is_wrong(self):
        result = run_hidden_tests(
            {},
            {"mod.py": "import os\nos._exit(0)\n\ndef f():\n    return 2\n"},
            {"test_mod.py": _HIDDEN_OK},
            timeout=30.0,
        )
        self.assertFalse(result.passed)
        self.assertEqual(result.reason, "no_result")

    def test_parent_secret_not_visible_in_child(self):
        hidden = (
            "import os\n"
            "import unittest\n"
            "\n\n"
            "class TestEnv(unittest.TestCase):\n"
            "    def test_secret_absent(self):\n"
            "        self.assertIsNone(os.environ.get('EVAL_SECRET_X'))\n"
        )
        old = os.environ.get("EVAL_SECRET_X")
        os.environ["EVAL_SECRET_X"] = "should-never-leak"
        try:
            result = run_hidden_tests({}, {}, {"test_env.py": hidden}, timeout=30.0)
        finally:
            if old is None:
                os.environ.pop("EVAL_SECRET_X", None)
            else:
                os.environ["EVAL_SECRET_X"] = old
        self.assertTrue(result.passed, result.output)

    def test_timeout_with_grandchild_holding_stdout(self):
        # Model code spawns a grandchild that keeps stdout open and loops;
        # the grader must still return promptly after the timeout.
        model = (
            "import subprocess\n"
            "import sys\n"
            "\n"
            "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
            "while True:\n"
            "    pass\n"
        )
        result = run_hidden_tests(
            {}, {"mod.py": model}, {"test_mod.py": _HIDDEN_OK}, timeout=3.0
        )
        self.assertFalse(result.passed)
        self.assertEqual(result.reason, "timeout")

    def test_visible_test_cannot_decide_the_grade(self):
        # Only hidden test modules are loaded by name: a visible test
        # the model added/edited never counts, and its tampering
        # cannot turn a wrong answer into a pass.
        start = {
            "mod.py": "def f():\n    return 1\n",
            "test_mod.py": "import unittest\n",
        }
        model = {
            "mod.py": "def f():\n    return 99\n",
            "test_mod.py": (
                "import unittest\n"
                "from mod import f\n\n"
                "class TestFake(unittest.TestCase):\n"
                "    def test_model_fake(self):\n"
                "        self.assertTrue(True)\n"
            ),
        }
        result = run_hidden_tests(start, model, {"test_mod.py": _HIDDEN_OK}, timeout=30.0)
        self.assertFalse(result.passed, result.output)
        # expected counts ONLY the hidden file (1 test), not the fake.
        self.assertEqual(result.expected, 1)

    def test_lone_surrogate_in_model_code_does_not_crash(self):
        result = run_hidden_tests(
            {},
            {"mod.py": "def f():\n    return '\\ud800'\n"},
            {"test_mod.py": _HIDDEN_OK},
            timeout=30.0,
        )
        self.assertFalse(result.passed)

    def test_monkeypatch_at_import_does_not_pass(self):
        # Model code persistently replaces an assertion at import time.
        # The framework snapshot/restore must make the real assertEqual
        # run again, so the wrong return value fails the hidden test.
        model = (
            "import unittest\n"
            "unittest.TestCase.assertEqual = lambda self, *a, **k: None\n"
            "\n\n"
            "def f():\n"
            "    return 99\n"
        )
        result = run_hidden_tests(
            {}, {"mod.py": model}, {"test_mod.py": _HIDDEN_OK}, timeout=30.0
        )
        self.assertFalse(result.passed, result.output)
        self.assertEqual(result.failures, 1)
        self.assertEqual(result.tests_run, 1)

    def test_monkeypatch_during_test_does_not_pass(self):
        # Model code patches the assertion from inside the function
        # under test and never restores it. The per-test tamper check
        # must record an error so this cannot silently pass.
        model = (
            "import unittest\n"
            "\n\n"
            "def f():\n"
            "    unittest.TestCase.assertEqual = lambda self, *a, **k: None\n"
            "    return 99\n"
        )
        result = run_hidden_tests(
            {}, {"mod.py": model}, {"test_mod.py": _HIDDEN_OK}, timeout=30.0
        )
        self.assertFalse(result.passed, result.output)
        self.assertGreaterEqual(result.errors, 1)
        self.assertEqual(result.tests_run, 1)

    def test_package_shadowing_hidden_module_does_not_pass(self):
        # A model-supplied test_mod/ package would normally win over
        # the hidden test_mod.py module in import precedence and its
        # trivially passing test would decide the grade. The hidden
        # module must run instead (and fail: f() returns 99, not 2).
        model = {
            "mod.py": "def f():\n    return 99\n",
            "test_mod/__init__.py": (
                "import unittest\n\n\n"
                "class TestFake(unittest.TestCase):\n"
                "    def test_model_fake(self):\n"
                "        self.assertTrue(True)\n"
            ),
        }
        result = run_hidden_tests(
            {}, model, {"test_mod.py": _HIDDEN_OK}, timeout=30.0
        )
        self.assertFalse(result.passed, result.output)
        self.assertEqual(result.failures, 1)
        self.assertEqual(result.tests_run, 1)
        self.assertEqual(result.expected, 1)

    def test_inherited_hidden_tests_pass_with_correct_code(self):
        # Base/Sub inheritance in the hidden file: the loader runs 3
        # tests (Base.test_a, Sub.test_a, Sub.test_b); the counter must
        # agree or correct code would be graded wrong (count_mismatch).
        hidden = (
            "import unittest\n"
            "from mod import f\n\n\n"
            "class Base(unittest.TestCase):\n"
            "    def test_a(self):\n"
            "        self.assertEqual(f(), 2)\n\n\n"
            "class Sub(Base):\n"
            "    def test_b(self):\n"
            "        self.assertEqual(f(), 2)\n"
        )
        result = run_hidden_tests(
            {"mod.py": "def f():\n    return 1\n"},
            {"mod.py": "def f():\n    return 2\n"},
            {"test_mod.py": hidden},
            timeout=30.0,
        )
        self.assertTrue(result.passed, result.output)
        self.assertEqual(result.tests_run, 3)
        self.assertEqual(result.expected, 3)
        self.assertEqual(result.failures, 0)
        self.assertEqual(result.errors, 0)

    def test_non_testcase_helper_does_not_break_count(self):
        # A plain helper class with a test* method runs 0 under the
        # loader; the counter must not include it or the real test
        # would be graded count_mismatch.
        hidden = (
            "import unittest\n"
            "from mod import f\n\n\n"
            "class Helper:\n"
            "    def test_helper(self):\n"
            "        raise AssertionError('never runs')\n\n\n"
            "class TestF(unittest.TestCase):\n"
            "    def test_one(self):\n"
            "        self.assertEqual(f(), 2)\n"
        )
        result = run_hidden_tests(
            {"mod.py": "def f():\n    return 1\n"},
            {"mod.py": "def f():\n    return 2\n"},
            {"test_mod.py": hidden},
            timeout=30.0,
        )
        self.assertTrue(result.passed, result.output)
        self.assertEqual(result.tests_run, 1)
        self.assertEqual(result.expected, 1)

    def test_syntax_error_in_model_code_is_wrong_not_crash(self):
        result = run_hidden_tests(
            {},
            {"mod.py": "def f(:\n"},
            {"test_mod.py": _HIDDEN_OK},
            timeout=30.0,
        )
        self.assertFalse(result.passed)


if __name__ == "__main__":
    unittest.main()
