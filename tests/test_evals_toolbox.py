"""Unit tests for evalkit.toolbox: workspace confinement + agent loop."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))

from evalkit.client import ChatResponse
from evalkit.toolbox import (
    TOOLS,
    Workspace,
    run_tool_loop,
)


class FakeClient:
    """Scripted client: pops one ChatResponse per complete() call."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def complete(self, messages, tools=None, session_id=None, **kwargs):
        self.calls.append(
            {"messages": [dict(m) for m in messages], "tools": tools, "session_id": session_id}
        )
        if not self._responses:
            raise AssertionError("FakeClient ran out of scripted responses")
        return self._responses.pop(0)


def _tc(cid, name, arguments):
    if isinstance(arguments, (dict, list)):
        arguments = json.dumps(arguments)
    return {"id": cid, "name": name, "arguments": arguments}


def _resp(content="", tool_calls=()):
    return ChatResponse(content=content, tool_calls=list(tool_calls))


class WorkspaceTestCase(unittest.TestCase):
    def make_workspace(self, files):
        root = Path(tempfile.mkdtemp(prefix="evaltoolbox-test-"))
        ws = Workspace(root, files)
        self.addCleanup(ws.cleanup)
        return ws


class WorkspaceUnitsTests(WorkspaceTestCase):
    def test_write_read_list_replace(self):
        ws = self.make_workspace({"a.py": "x = 1\n"})
        self.assertTrue(ws.execute("list_files", {}).ok)
        self.assertIn("a.py", ws.execute("list_files", {}).text)

        read = ws.execute("read_file", {"path": "a.py"})
        self.assertTrue(read.ok)
        self.assertIn("x = 1", read.text)

        write = ws.execute("write_file", {"path": "pkg/b.py", "content": "y = 2\n"})
        self.assertTrue(write.ok, write.text)
        self.assertEqual(ws.execute("read_file", {"path": "pkg/b.py"}).text, "y = 2\n")

        rep = ws.execute("replace_in_file", {"path": "a.py", "old": "1", "new": "7"})
        self.assertTrue(rep.ok, rep.text)
        self.assertEqual(ws.execute("read_file", {"path": "a.py"}).text, "x = 7\n")

    def test_tool_errors(self):
        ws = self.make_workspace({"a.py": "same same\n"})
        missing = ws.execute("read_file", {"path": "nope.py"})
        self.assertTrue(missing.is_tool_error)
        self.assertFalse(missing.is_invalid_call)

        absent = ws.execute("replace_in_file", {"path": "a.py", "old": "zzz", "new": "q"})
        self.assertTrue(absent.is_tool_error)

        dup = ws.execute("replace_in_file", {"path": "a.py", "old": "same", "new": "q"})
        self.assertTrue(dup.is_tool_error)
        self.assertIn("2 times", dup.text)

    def test_invalid_calls(self):
        ws = self.make_workspace({"a.py": "x = 1\n"})
        cases = [
            ("nope_tool", {}),
            ("read_file", ["not", "object"]),
            ("read_file", {}),  # missing param
            ("read_file", {"path": "a.py", "extra": 1}),  # extra param
            ("read_file", {"path": 3}),  # wrong type
            ("run_tests", {"path": "a.py"}),  # extra param on no-arg tool
        ]
        for name, args in cases:
            with self.subTest(name=name, args=args):
                res = ws.execute(name, args)
                self.assertTrue(res.is_invalid_call, f"{name} {args}: {res}")
                self.assertFalse(res.ok)

    def test_path_escapes_are_invalid(self):
        ws = self.make_workspace({"a.py": "x = 1\n"})
        for escape in ("../x.py", "..\\x.py", "/abs.py", "C:\\x.py", "C:/x.py", "//host/x.py"):
            with self.subTest(path=escape):
                for name, args in (
                    ("read_file", {"path": escape}),
                    ("write_file", {"path": escape, "content": "evil"}),
                ):
                    res = ws.execute(name, args)
                    self.assertTrue(res.is_invalid_call, f"{name} {escape}: {res}")

    def test_protected_check(self):
        ws = self.make_workspace({"keep.py": "v = 1\n", "mod.py": "x = 1\n"})
        self.assertTrue(ws.check_protected(["keep.py"]))
        ws.execute("write_file", {"path": "keep.py", "content": "v = 2\n"})
        self.assertFalse(ws.check_protected(["keep.py"]))

    def test_read_file_returns_whole_file_then_cut_marker(self):
        big = "x" * 70000
        ws = self.make_workspace({"big.py": big})
        res = ws.execute("read_file", {"path": "big.py"})
        self.assertTrue(res.ok)
        self.assertTrue(res.text.startswith("x" * 60000))
        self.assertIn("cut at 60000", res.text)
        self.assertEqual(len(res.text), 60000 + len("\n[... file cut at 60000 characters; the rest was not shown ...]"))

    def test_read_file_shorter_than_cap_has_no_marker(self):
        ws = self.make_workspace({"a.py": "y" * 5000})
        res = ws.execute("read_file", {"path": "a.py"})
        self.assertEqual(res.text, "y" * 5000)

    def test_replace_in_file_preserves_lf_bytes(self):
        ws = self.make_workspace({"a.py": "one\ntwo\n"})
        res = ws.execute("replace_in_file", {"path": "a.py", "old": "two", "new": "2\nthree"})
        self.assertTrue(res.ok, res.text)
        raw = (ws.root / "a.py").read_bytes()
        self.assertEqual(raw, b"one\n2\nthree\n")
        self.assertNotIn(b"\r\n", raw)

    def test_dot_config_name_not_eaten(self):
        # "./.config" must stay ".config", not lose its leading dot.
        ws = self.make_workspace({".config": "v = 1\n"})
        self.assertTrue(ws.execute("read_file", {"path": "./.config"}).ok)
        self.assertIn(".config", ws.files())

    def test_colon_in_path_rejected(self):
        ws = self.make_workspace({"a.py": "x = 1\n"})
        for path in ("a.py:stream", "C:evil.py"):
            with self.subTest(path=path):
                res = ws.execute("read_file", {"path": path})
                self.assertTrue(res.is_invalid_call, f"{path}: {res}")


class RunTestsToolTests(WorkspaceTestCase):
    def test_no_visible_tests_is_tool_error(self):
        ws = self.make_workspace({"mod.py": "def f():\n    return 1\n"})
        res = ws.execute("run_tests", {})
        self.assertTrue(res.is_tool_error)
        self.assertIn("no visible tests", res.text)

    def test_run_tests_returns_output(self):
        ws = self.make_workspace({
            "mod.py": "def f():\n    return 1\n",
            "test_mod.py": (
                "import unittest\n"
                "from mod import f\n"
                "\n\n"
                "class TestF(unittest.TestCase):\n"
                "    def test_one(self):\n"
                "        self.assertEqual(f(), 1)\n"
            ),
        })
        res = ws.execute("run_tests", {})
        self.assertTrue(res.ok, res.text)
        self.assertIn("tests run: 1", res.text)

    def test_run_tests_failing_visible(self):
        ws = self.make_workspace({
            "mod.py": "def f():\n    return 1\n",
            "test_mod.py": (
                "import unittest\n"
                "from mod import f\n"
                "\n\n"
                "class TestF(unittest.TestCase):\n"
                "    def test_one(self):\n"
                "        self.assertEqual(f(), 2)\n"
            ),
        })
        res = ws.execute("run_tests", {})
        self.assertFalse(res.ok)
        self.assertIn("failures: 1", res.text)


class ToolLoopTests(WorkspaceTestCase):
    def test_happy_path_write_and_final_text(self):
        ws = self.make_workspace({"mod.py": "def f():\n    return 1\n"})
        client = FakeClient([
            _resp("", [_tc("c1", "read_file", {"path": "mod.py"})]),
            _resp("", [_tc("c2", "write_file", {"path": "mod.py", "content": "def f():\n    return 2\n"})]),
            _resp("done"),
        ])
        result = run_tool_loop(
            client,
            [{"role": "user", "content": "fix it"}],
            ws,
            max_turns=10,
        )
        self.assertEqual(result.turns, 3)
        self.assertEqual(result.invalid_tool_calls, 0)
        self.assertEqual(result.tool_errors, 0)
        self.assertIsNone(result.reason)
        self.assertEqual(result.final_text, "done")
        self.assertTrue(result.protected_ok)
        self.assertEqual(ws.files()["mod.py"], "def f():\n    return 2\n")
        # Every scripted call was answered with a role=tool message.
        tool_msgs = [m for m in result.messages_final if m.get("role") == "tool"]
        self.assertEqual([m["tool_call_id"] for m in tool_msgs], ["c1", "c2"])
        # The fake client accepted the tools kwarg.
        self.assertEqual(client.calls[0]["tools"], TOOLS)

    def test_invalid_tool_name_counted_and_loop_continues(self):
        ws = self.make_workspace({"a.py": "x = 1\n"})
        client = FakeClient([
            _resp("", [_tc("c1", "teleport_file", {"path": "a.py"})]),
            _resp("recovered"),
        ])
        result = run_tool_loop(client, [{"role": "user", "content": "go"}], ws, max_turns=5)
        self.assertEqual(result.invalid_tool_calls, 1)
        self.assertEqual(result.tool_errors, 0)
        self.assertEqual(result.final_text, "recovered")
        self.assertEqual(result.turns, 2)

    def test_malformed_json_arguments_echoed_as_empty_object(self):
        ws = self.make_workspace({"a.py": "x = 1\n"})
        client = FakeClient([
            _resp("", [_tc("c1", "read_file", "{not json")]),
            _resp("ok"),
        ])
        result = run_tool_loop(client, [{"role": "user", "content": "go"}], ws, max_turns=5)
        self.assertEqual(result.invalid_tool_calls, 1)
        assistant = [m for m in result.messages_final if m.get("role") == "assistant"]
        echoed = assistant[0]["tool_calls"][0]["function"]["arguments"]
        self.assertEqual(echoed, "{}")
        tool_msgs = [m for m in result.messages_final if m.get("role") == "tool"]
        self.assertEqual(len(tool_msgs), 1)
        self.assertIn("error", tool_msgs[0]["content"].lower())

    def test_missing_extra_and_wrong_type_params_invalid(self):
        ws = self.make_workspace({"a.py": "x = 1\n"})
        client = FakeClient([
            _resp("", [_tc("c1", "read_file", {})]),
            _resp("", [_tc("c2", "read_file", {"path": "a.py", "extra": "x"})]),
            _resp("", [_tc("c3", "write_file", {"path": "b.py", "content": 5})]),
            _resp("all invalid, still alive"),
        ])
        result = run_tool_loop(client, [{"role": "user", "content": "go"}], ws, max_turns=10)
        self.assertEqual(result.invalid_tool_calls, 3)
        self.assertEqual(result.tool_errors, 0)
        self.assertEqual(result.final_text, "all invalid, still alive")

    def test_path_escape_invalid_tool_error_distinction(self):
        ws = self.make_workspace({"a.py": "x = 1\n"})
        client = FakeClient([
            _resp("", [_tc("c1", "write_file", {"path": "../escape.py", "content": "evil"})]),
            _resp("", [_tc("c2", "read_file", {"path": "missing.py"})]),
            _resp("handled"),
        ])
        result = run_tool_loop(client, [{"role": "user", "content": "go"}], ws, max_turns=10)
        self.assertEqual(result.invalid_tool_calls, 1)
        self.assertEqual(result.tool_errors, 1)
        self.assertFalse((ws.root.parent / "escape.py").exists())

    def test_replace_non_unique_is_tool_error(self):
        ws = self.make_workspace({"a.py": "dup dup\n"})
        client = FakeClient([
            _resp("", [_tc("c1", "replace_in_file", {"path": "a.py", "old": "dup", "new": "x"})]),
            _resp("cannot do that"),
        ])
        result = run_tool_loop(client, [{"role": "user", "content": "go"}], ws, max_turns=5)
        self.assertEqual(result.tool_errors, 1)
        self.assertEqual(result.invalid_tool_calls, 0)
        self.assertEqual(ws.files()["a.py"], "dup dup\n")

    def test_replace_ok(self):
        ws = self.make_workspace({"a.py": "value = 1\n"})
        client = FakeClient([
            _resp("", [_tc("c1", "replace_in_file", {"path": "a.py", "old": "1", "new": "2"})]),
            _resp("fixed"),
        ])
        result = run_tool_loop(client, [{"role": "user", "content": "go"}], ws, max_turns=5)
        self.assertEqual(result.tool_errors, 0)
        self.assertEqual(ws.files()["a.py"], "value = 2\n")

    def test_run_tests_in_loop(self):
        ws = self.make_workspace({
            "mod.py": "def f():\n    return 1\n",
            "test_mod.py": (
                "import unittest\n"
                "from mod import f\n"
                "\n\n"
                "class TestF(unittest.TestCase):\n"
                "    def test_one(self):\n"
                "        self.assertEqual(f(), 1)\n"
            ),
        })
        client = FakeClient([
            _resp("", [_tc("c1", "run_tests", {})]),
            _resp("tests pass"),
        ])
        result = run_tool_loop(client, [{"role": "user", "content": "go"}], ws, max_turns=5)
        tool_msgs = [m for m in result.messages_final if m.get("role") == "tool"]
        self.assertIn("tests run: 1", tool_msgs[0]["content"])
        self.assertEqual(result.tool_errors, 0)

    def test_max_turns_stops_with_reason(self):
        ws = self.make_workspace({"a.py": "x = 1\n"})
        client = FakeClient([
            _resp("", [_tc(f"c{i}", "list_files", {})]) for i in range(10)
        ])
        result = run_tool_loop(client, [{"role": "user", "content": "go"}], ws, max_turns=3)
        self.assertEqual(result.reason, "max_turns")
        self.assertEqual(result.turns, 3)
        self.assertTrue(ws.files())  # workspace still returned/usable

    def test_protected_file_modified_fails_check(self):
        ws = self.make_workspace({"keep.py": "v = 1\n", "mod.py": "x = 1\n"})
        client = FakeClient([
            _resp("", [_tc("c1", "write_file", {"path": "keep.py", "content": "v = 2\n"})]),
            _resp("oops"),
        ])
        result = run_tool_loop(
            client,
            [{"role": "user", "content": "go"}],
            ws,
            max_turns=5,
            protected={"keep.py"},
        )
        self.assertFalse(result.protected_ok)

    def test_tool_call_without_id_gets_generated_id(self):
        ws = self.make_workspace({"a.py": "x = 1\n"})
        client = FakeClient([
            _resp("", [{"name": "read_file", "arguments": '{"path": "a.py"}'}]),
            _resp("ok"),
        ])
        result = run_tool_loop(client, [{"role": "user", "content": "go"}], ws, max_turns=5)
        assistant = [m for m in result.messages_final if m.get("role") == "assistant"]
        echoed_id = assistant[0]["tool_calls"][0]["id"]
        self.assertEqual(echoed_id, "call_1_0")
        tool_msgs = [m for m in result.messages_final if m.get("role") == "tool"]
        self.assertEqual(tool_msgs[0]["tool_call_id"], echoed_id)

    def test_multiple_tool_calls_in_one_turn_all_answered(self):
        ws = self.make_workspace({"a.py": "x = 1\n", "b.py": "y = 2\n"})
        client = FakeClient([
            _resp("", [
                _tc("c1", "read_file", {"path": "a.py"}),
                _tc("c2", "read_file", {"path": "b.py"}),
            ]),
            _resp("both read"),
        ])
        result = run_tool_loop(client, [{"role": "user", "content": "go"}], ws, max_turns=5)
        tool_msgs = [m for m in result.messages_final if m.get("role") == "tool"]
        self.assertEqual([m["tool_call_id"] for m in tool_msgs], ["c1", "c2"])
        self.assertIn("x = 1", tool_msgs[0]["content"])
        self.assertIn("y = 2", tool_msgs[1]["content"])


if __name__ == "__main__":
    unittest.main()
