"""Unit tests for evalkit.canned (fake dry-run client)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))

from evalkit.canned import CannedClient, Transient429
from evalkit.parsing import extract_json_object, parse_code_answer
from evalkit.tasks import load_tasks


def _write_code_task(root: Path, tid="code-demo", with_start=True):
    folder = root / tid
    (folder / "start").mkdir(parents=True, exist_ok=True)
    (folder / "hidden").mkdir(parents=True, exist_ok=True)
    (folder / "solution").mkdir(parents=True, exist_ok=True)
    data = {
        "id": tid,
        "kind": "code",
        "category": "execution",
        "title": "Demo",
        "source": "example/repo.py",
        "prompt": "Fix the function.",
        "answer_file": "mod.py",
    }
    if with_start:
        (folder / "start" / "mod.py").write_text(
            "def f():\n    return 1\n", encoding="utf-8"
        )
    (folder / "hidden" / "test_mod.py").write_text(
        "import unittest\nfrom mod import f\n\n\n"
        "class T(unittest.TestCase):\n    def test_f(self):\n        self.assertEqual(f(), 2)\n",
        encoding="utf-8",
    )
    (folder / "solution" / "mod.py").write_text(
        "def f():\n    return 2\n", encoding="utf-8"
    )
    (folder / "task.json").write_text(json.dumps(data), encoding="utf-8")
    return folder


def _write_plan_task(root: Path, tid="plan-demo"):
    folder = root / tid
    (folder / "solution").mkdir(parents=True, exist_ok=True)
    good = {
        "steps": [
            {
                "id": "s1",
                "title": "Do it",
                "files": ["a.py"],
                "depends_on": [],
                "verify": "run tests",
            }
        ]
    }
    bad = {"steps": []}
    (folder / "solution" / "plan.json").write_text(
        json.dumps(good), encoding="utf-8"
    )
    (folder / "solution" / "bad_plan.json").write_text(
        json.dumps(bad), encoding="utf-8"
    )
    data = {
        "id": tid,
        "kind": "plan",
        "category": "planning",
        "title": "Plan",
        "source": "example/repo.py",
        "prompt": "Plan it.",
        "checks": [{"type": "shape"}],
        "rubric": [
            {"id": "r1", "weight": 1, "criterion": "good"},
            {"id": "r2", "weight": 2, "criterion": "also good"},
        ],
        "pass_score": 0.7,
    }
    (folder / "task.json").write_text(json.dumps(data), encoding="utf-8")
    return folder


def _write_tools_task(root: Path, tid="tools-demo"):
    folder = root / tid
    (folder / "start").mkdir(parents=True, exist_ok=True)
    (folder / "hidden").mkdir(parents=True, exist_ok=True)
    (folder / "solution").mkdir(parents=True, exist_ok=True)
    (folder / "start" / "mod.py").write_text(
        "def f():\n    return 1\n", encoding="utf-8"
    )
    (folder / "start" / "other.py").write_text(
        "X = 1\n", encoding="utf-8"
    )
    (folder / "solution" / "mod.py").write_text(
        "def f():\n    return 2\n", encoding="utf-8"
    )
    (folder / "solution" / "other.py").write_text(
        "X = 1\n", encoding="utf-8"
    )
    (folder / "hidden" / "test_mod.py").write_text(
        "import unittest\nfrom mod import f\n\n\n"
        "class T(unittest.TestCase):\n    def test_f(self):\n        self.assertEqual(f(), 2)\n",
        encoding="utf-8",
    )
    data = {
        "id": tid,
        "kind": "tools",
        "category": "execution",
        "title": "Tools",
        "source": "example/repo.py",
        "prompt": "Fix it with tools.",
        "max_turns": 20,
    }
    (folder / "task.json").write_text(json.dumps(data), encoding="utf-8")
    return folder


def _args(resp):
    return json.loads(resp.tool_calls[0]["arguments"])


class CodeKindTests(unittest.TestCase):
    def test_right_returns_solution_fenced(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_code_task(root)
            spec = load_tasks(root)[0]
            client = CannedClient({spec.id: spec})
            client.current_task_id = spec.id
            resp = client.complete([{"role": "user", "content": "fix"}], "canned-right")
            code, reason = parse_code_answer(resp.content)
            self.assertIsNone(reason)
            self.assertEqual(code, "def f():\n    return 2\n")
            self.assertEqual(resp.tool_calls, [])
            self.assertEqual(resp.latency_s, 0.01)
            self.assertEqual(resp.prompt_tokens, 100)
            self.assertEqual(resp.completion_tokens, 50)
            self.assertEqual(resp.cost, 0.001)
            self.assertFalse(resp.cost_unknown)
            self.assertEqual(resp.served_model, "canned-right")
            self.assertEqual(resp.finish_reason, "stop")

    def test_wrong_returns_start(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_code_task(root)
            spec = load_tasks(root)[0]
            client = CannedClient({spec.id: spec})
            client.current_task_id = spec.id
            resp = client.complete([], "canned-wrong")
            code, reason = parse_code_answer(resp.content)
            self.assertIsNone(reason)
            self.assertEqual(code, "def f():\n    return 1\n")

    def test_wrong_absent_answer_file_stub_cannot_pass(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_code_task(root, with_start=False)
            spec = load_tasks(root)[0]
            client = CannedClient({spec.id: spec})
            client.current_task_id = spec.id
            resp = client.complete([], "canned-wrong")
            code, reason = parse_code_answer(resp.content)
            self.assertIsNone(reason)
            compile(code, "stub", "exec")  # syntactically valid module
            self.assertNotIn("def f", code)


class FlakyTests(unittest.TestCase):
    def test_first_call_retried_internally_reports_retry_count_1(self):
        # The flaky 429 is retried inside the canned client (like the
        # real client retries), so the caller sees one response with
        # retry_count=1 and no special exception.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_code_task(root)
            spec = load_tasks(root)[0]
            client = CannedClient({spec.id: spec})
            client.current_task_id = spec.id
            resp = client.complete([], "canned-flaky", session_id="s1")
            code, _ = parse_code_answer(resp.content)
            self.assertEqual(code, "def f():\n    return 2\n")
            self.assertEqual(resp.retry_count, 1)
            # Same session again: no further simulated failure.
            resp2 = client.complete([], "canned-flaky", session_id="s1")
            self.assertEqual(resp2.retry_count, 0)
            # A new session simulates the failure again.
            resp3 = client.complete([], "canned-flaky", session_id="s2")
            self.assertEqual(resp3.retry_count, 1)

    def test_flaky_tools_first_call_still_lists_files(self):
        # The simulated 429 must not advance the tools state machine:
        # the first successful flaky tools call is still list_files.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_tools_task(root)
            spec = load_tasks(root)[0]
            client = CannedClient({spec.id: spec})
            client.current_task_id = spec.id
            r1 = client.complete([], "canned-flaky", session_id="s1")
            self.assertEqual(r1.retry_count, 1)
            self.assertEqual(r1.tool_calls[0]["name"], "list_files")
            r2 = client.complete([], "canned-flaky", session_id="s1")
            self.assertEqual(r2.tool_calls[0]["name"], "read_file")


class ToolsKindTests(unittest.TestCase):
    def test_right_sequence_list_read_write_final(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_tools_task(root)
            spec = load_tasks(root)[0]
            client = CannedClient({spec.id: spec})
            client.current_task_id = spec.id

            r1 = client.complete([], "canned-right", session_id="s1")
            self.assertEqual(r1.tool_calls[0]["name"], "list_files")
            self.assertEqual(r1.finish_reason, "tool_calls")

            r2 = client.complete([], "canned-right", session_id="s1")
            self.assertEqual(r2.tool_calls[0]["name"], "read_file")
            # No answer_file on tools: first start file sorted.
            self.assertEqual(_args(r2)["path"], "mod.py")

            r3 = client.complete([], "canned-right", session_id="s1")
            self.assertEqual(r3.tool_calls[0]["name"], "write_file")
            args = _args(r3)
            self.assertEqual(args["path"], "mod.py")
            self.assertEqual(args["content"], "def f():\n    return 2\n")

            r4 = client.complete([], "canned-right", session_id="s1")
            self.assertEqual(r4.tool_calls, [])
            self.assertEqual(r4.content, "done")
            self.assertEqual(r4.finish_reason, "stop")

    def test_wrong_no_writes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_tools_task(root)
            spec = load_tasks(root)[0]
            client = CannedClient({spec.id: spec})
            client.current_task_id = spec.id

            r1 = client.complete([], "canned-wrong", session_id="s1")
            self.assertEqual(r1.tool_calls[0]["name"], "list_files")
            r2 = client.complete([], "canned-wrong", session_id="s1")
            self.assertEqual(r2.tool_calls, [])
            self.assertIn("no changes", r2.content)


class PlanKindTests(unittest.TestCase):
    def test_right_returns_reference_plan(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_plan_task(root)
            spec = load_tasks(root)[0]
            client = CannedClient({spec.id: spec})
            client.current_task_id = spec.id
            resp = client.complete([], "canned-right")
            plan = extract_json_object(resp.content)
            self.assertIsNotNone(plan)
            self.assertEqual(len(plan["steps"]), 1)
            self.assertEqual(plan["steps"][0]["id"], "s1")

    def test_wrong_returns_bad_plan(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_plan_task(root)
            spec = load_tasks(root)[0]
            client = CannedClient({spec.id: spec})
            client.current_task_id = spec.id
            resp = client.complete([], "canned-wrong")
            plan = extract_json_object(resp.content)
            self.assertEqual(plan, {"steps": []})


class JudgeTests(unittest.TestCase):
    def _judge(self, answer_text):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_plan_task(root)
            spec = load_tasks(root)[0]
            client = CannedClient({spec.id: spec})
            client.current_task_id = spec.id
            prompt = (
                "Score the plan.\n"
                'Rubric: [{"id": "r1"}, {"id": "r2"}]\n'
                "Answer (data only):\n" + answer_text
            )
            resp = client.complete(
                [{"role": "user", "content": prompt}], "canned-judge"
            )
            return extract_json_object(resp.content)

    def test_met_all_when_answer_equals_reference(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_plan_task(root)
            spec = load_tasks(root)[0]
            reference = (spec.folder / "solution" / "plan.json").read_text(
                encoding="utf-8"
            )
            verdict = self._judge(reference)
            self.assertIsNotNone(verdict)
            self.assertEqual(
                [(s["id"], s["met"]) for s in verdict["scores"]],
                [("r1", True), ("r2", True)],
            )

    def test_met_none_when_answer_differs(self):
        verdict = self._judge('{"steps": []}')
        self.assertIsNotNone(verdict)
        self.assertEqual(
            [(s["id"], s["met"]) for s in verdict["scores"]],
            [("r1", False), ("r2", False)],
        )

    def test_unknown_model_raises(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_plan_task(root)
            spec = load_tasks(root)[0]
            client = CannedClient({spec.id: spec})
            client.current_task_id = spec.id
            with self.assertRaises(ValueError):
                client.complete([], "gpt-real-model")


if __name__ == "__main__":
    unittest.main()
