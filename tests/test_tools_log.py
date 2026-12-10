"""Tests for tools_log (and minimal integration with opencode_session)."""

from __future__ import annotations

import asyncio
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools_log import ToolSetTracker, format_tools_line, tool_names


class ToolNamesTests(unittest.TestCase):
    def test_openai_format(self) -> None:
        data = {
            "tools": [
                {"type": "function", "function": {"name": "Read"}},
                {"type": "function", "function": {"name": "Bash"}},
            ]
        }
        self.assertEqual(tool_names(data), ["Read", "Bash"])

    def test_anthropic_format(self) -> None:
        data = {
            "tools": [
                {"name": "Read", "input_schema": {"type": "object"}},
                {"name": "Edit", "input_schema": {"type": "object"}},
            ]
        }
        self.assertEqual(tool_names(data), ["Read", "Edit"])

    def test_anthropic_server_tool(self) -> None:
        data = {
            "tools": [
                {"type": "web_search_20250305", "name": "web_search"},
                {"name": "Read", "input_schema": {}},
            ]
        }
        self.assertEqual(tool_names(data), ["web_search", "Read"])

    def test_mixed_formats_keep_request_order(self) -> None:
        data = {
            "tools": [
                {"name": "anthropic_first"},
                {"type": "function", "function": {"name": "openai_second"}},
                {"type": "web_search_20250305", "name": "web_search"},
                {"name": "anthropic_last", "input_schema": {}},
            ]
        }
        self.assertEqual(
            tool_names(data),
            ["anthropic_first", "openai_second", "web_search", "anthropic_last"],
        )

    def test_missing_none_or_empty_tools(self) -> None:
        for data in ({}, {"tools": None}, {"tools": []}, {"tools": "Read"}, None, "odd", 42, []):
            with self.subTest(data=data):
                self.assertEqual(tool_names(data), [])

    def test_odd_entries_are_skipped_never_raise(self) -> None:
        data = {
            "tools": [
                None,
                42,
                "Read",
                {},
                {"name": ""},
                {"name": None},
                {"function": {}},
                {"function": {"name": 123}},
                {"function": "Read"},
                {"type": "function"},
                {"name": "Good"},
                {"function": {"name": "AlsoGood"}},
            ]
        }
        self.assertEqual(tool_names(data), ["Good", "AlsoGood"])


class FormatToolsLineTests(unittest.TestCase):
    def test_basic_line(self) -> None:
        self.assertEqual(format_tools_line("executor", ["a", "b", "c"]), "[tools] executor (3): a, b, c")

    def test_zero_tools_line(self) -> None:
        self.assertEqual(format_tools_line("executor", []), "[tools] executor (0): no tools")
        self.assertEqual(format_tools_line("executor", None), "[tools] executor (0): no tools")

    def test_exactly_at_limit_has_no_suffix(self) -> None:
        self.assertEqual(format_tools_line("executor", ["a", "b", "c"], limit=3), "[tools] executor (3): a, b, c")

    def test_above_limit_shows_more_suffix(self) -> None:
        self.assertEqual(
            format_tools_line("executor", ["a", "b", "c", "d", "e"], limit=3),
            "[tools] executor (5): a, b, c, ..., (+2 more)",
        )

    def test_default_limit_is_40(self) -> None:
        names = [f"t{i}" for i in range(45)]
        line = format_tools_line("fast", names)
        self.assertTrue(line.startswith("[tools] fast (45): t0, t1,"))
        self.assertIn("t39", line)
        self.assertNotIn("t40", line)
        self.assertNotIn("t44", line)
        self.assertTrue(line.endswith("..., (+5 more)"))


class ToolSetTrackerTests(unittest.TestCase):
    def test_first_time_is_changed(self) -> None:
        tracker = ToolSetTracker()
        self.assertTrue(tracker.changed("s1", "executor", ["a", "b"]))

    def test_no_change_same_set_any_order(self) -> None:
        tracker = ToolSetTracker()
        self.assertTrue(tracker.changed("s1", "executor", ["a", "b"]))
        self.assertFalse(tracker.changed("s1", "executor", ["a", "b"]))
        self.assertFalse(tracker.changed("s1", "executor", ["b", "a"]))

    def test_change_is_changed(self) -> None:
        tracker = ToolSetTracker()
        self.assertTrue(tracker.changed("s1", "executor", ["a"]))
        self.assertTrue(tracker.changed("s1", "executor", ["a", "b"]))
        self.assertFalse(tracker.changed("s1", "executor", ["b", "a"]))
        self.assertTrue(tracker.changed("s1", "executor", []))

    def test_distinct_session_or_model_are_independent(self) -> None:
        tracker = ToolSetTracker()
        self.assertTrue(tracker.changed("s1", "executor", ["a"]))
        self.assertTrue(tracker.changed("s2", "executor", ["a"]))
        self.assertTrue(tracker.changed("s1", "fast", ["a"]))
        self.assertFalse(tracker.changed("s1", "executor", ["a"]))

    def test_first_time_with_zero_tools(self) -> None:
        tracker = ToolSetTracker()
        self.assertTrue(tracker.changed("s1", "executor", []))
        self.assertFalse(tracker.changed("s1", "executor", []))

    def test_bounded_keeps_at_most_1000_and_drops_oldest(self) -> None:
        tracker = ToolSetTracker()
        for i in range(1000):
            self.assertTrue(tracker.changed(f"s{i}", "executor", ["a"]))
        self.assertEqual(len(tracker), 1000)
        # The 1001st key evicts the oldest one (s0).
        self.assertTrue(tracker.changed("s1000", "executor", ["a"]))
        self.assertEqual(len(tracker), 1000)
        self.assertTrue(tracker.changed("s0", "executor", ["a"]))

    def test_bounded_with_small_max_keys(self) -> None:
        tracker = ToolSetTracker(max_keys=3)
        for sid in ("s0", "s1", "s2", "s3"):
            self.assertTrue(tracker.changed(sid, "executor", ["a"]))
        self.assertEqual(len(tracker), 3)
        self.assertTrue(tracker.changed("s0", "executor", ["a"]))


class OpencodeSessionImportTests(unittest.TestCase):
    def test_opencode_session_imports_without_error(self) -> None:
        import opencode_session

        self.assertTrue(hasattr(opencode_session, "OpencodeSessionHook"))
        self.assertTrue(hasattr(opencode_session, "proxy_handler_instance"))


class PreCallHookToolsLogTests(unittest.TestCase):
    def _data(self, tools):
        return {
            "model": "fast",
            "messages": [{"role": "user", "content": "hello"}],
            "tools": tools,
            "proxy_server_request": {"headers": {"x-opencode-session": "sess-test-tools"}},
        }

    def _call(self, hook, data):
        out = StringIO()
        with redirect_stdout(out):
            result = asyncio.run(hook.async_pre_call_hook(None, None, data, "chat"))
        return result, out.getvalue()

    def test_hook_logs_tools_once_per_set(self) -> None:
        import opencode_session

        hook = opencode_session.OpencodeSessionHook()
        tools = [{"type": "function", "function": {"name": "Read"}}]
        _, first = self._call(hook, self._data(tools))
        self.assertIn("[tools] fast (1): Read", first)

        _, second = self._call(hook, self._data(tools))
        self.assertNotIn("[tools]", second)

        changed_tools = tools + [{"name": "Edit", "input_schema": {}}]
        _, third = self._call(hook, self._data(changed_tools))
        self.assertIn("[tools] fast (2): Read, Edit", third)

    def test_hook_shows_requested_and_routed_model(self) -> None:
        from unittest.mock import patch

        import opencode_session

        hook = opencode_session.OpencodeSessionHook()
        data = {
            "model": "executor",
            "messages": [{"role": "user", "content": "hello"}],
            "tools": [{"name": "Read", "input_schema": {}}],
            "proxy_server_request": {"headers": {"x-opencode-session": "sess-test-routed"}},
        }
        with (
            patch.object(opencode_session, "route", return_value="executor@offpeak"),
            patch.object(opencode_session, "load_routing", return_value={}),
        ):
            result, out = self._call(hook, data)
        self.assertEqual(result["model"], "executor@offpeak")
        self.assertIn("[tools] executor -> executor@offpeak (1): Read", out)

    def test_hook_never_breaks_on_odd_tools(self) -> None:
        import opencode_session

        hook = opencode_session.OpencodeSessionHook()
        data = self._data(None)
        data["proxy_server_request"] = {"headers": {"x-opencode-session": "sess-test-odd"}}
        result, out = self._call(hook, data)
        self.assertIs(result, data)
        self.assertIn("[tools] fast (0): no tools", out)


if __name__ == "__main__":
    unittest.main()
