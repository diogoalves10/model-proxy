"""Tests for calls_log (logs/calls.jsonl records and rotation)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from calls_log import CallLogger, build_record, short_error  # noqa: E402

PAYLOAD = {
    "model": "deepseek-v4.1-flash",
    "model_group": "executor@offpeak",
    "custom_llm_provider": "openai",
    "response_time": 1.2345,
    "prompt_tokens": 100,
    "completion_tokens": 20,
    "total_tokens": 120,
    "response_cost": 0.00003,
    "stream": True,
    "litellm_call_id": "call-1",
    "trace_id": "trace-1",
    "messages": [{"role": "user", "content": "secret prompt"}],
    "response": "secret answer",
}
CONTEXT = {"session": "ses_abc", "alias": "executor", "routed": "executor@offpeak"}


class BuildRecordTests(unittest.TestCase):
    def test_success_record_has_routing_tokens_and_latency(self) -> None:
        record = build_record(PAYLOAD, CONTEXT, "success", start_time=0, end_time=1.5)
        self.assertEqual(record["session"], "ses_abc")
        self.assertEqual(record["alias"], "executor")
        self.assertEqual(record["routed"], "executor@offpeak")
        self.assertEqual(record["model"], "deepseek-v4.1-flash")
        self.assertTrue(record["offpeak"])
        self.assertEqual(record["latency_ms"], 1234)
        self.assertEqual(record["tokens"], {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120})
        self.assertEqual(record["start"], "1970-01-01T00:00:00.000+00:00")
        self.assertEqual(record["end"], "1970-01-01T00:00:01.500+00:00")
        self.assertEqual(record["status"], "success")

    def test_never_logs_message_content(self) -> None:
        line = json.dumps(build_record(PAYLOAD, CONTEXT, "success"))
        self.assertNotIn("secret", line)

    def test_fallback_when_answering_group_differs_from_alias(self) -> None:
        plain = build_record({**PAYLOAD, "model_group": "executor"}, {"alias": "executor"}, "success")
        self.assertFalse(plain["fallback"])
        other = build_record({**PAYLOAD, "model_group": "fast"}, {"alias": "executor"}, "success")
        self.assertTrue(other["fallback"])

    def test_failure_uses_error_information_then_exception(self) -> None:
        info = {"error_information": {"error_class": "RateLimitError", "error_message": "quota\n  reached"}}
        record = build_record({**PAYLOAD, **info}, CONTEXT, "failure")
        self.assertEqual(record["error_class"], "RateLimitError")
        self.assertEqual(record["error"], "quota reached")
        record = build_record({}, {}, "failure", error=ValueError("bad"))
        self.assertEqual(record["error_class"], "ValueError")
        self.assertEqual(record["error"], "bad")

    def test_missing_fields_are_dropped_not_null(self) -> None:
        record = build_record({}, {}, "success")
        self.assertEqual(record, {"status": "success", "offpeak": False, "fallback": False})

    def test_bad_values_do_not_raise(self) -> None:
        record = build_record({"response_time": "x", "prompt_tokens": True, "startTime": "nope"}, {}, "success")
        self.assertNotIn("latency_ms", record)
        self.assertNotIn("tokens", record)
        self.assertNotIn("start", record)

    def test_short_error_is_bounded_single_line(self) -> None:
        self.assertIsNone(short_error(None))
        text = short_error("a\n" * 500)
        assert text is not None
        self.assertLessEqual(len(text), 300)
        self.assertNotIn("\n", text)


class CallLoggerTests(unittest.TestCase):
    def test_appends_json_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "logs" / "calls.jsonl"
            logger = CallLogger(path)
            logger.append({"a": 1})
            logger.append({"b": "é"})
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual([json.loads(x) for x in lines], [{"a": 1}, {"b": "é"}])

    def test_rotates_past_max_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "calls.jsonl"
            logger = CallLogger(path, max_bytes=50)
            for i in range(5):
                logger.append({"i": i, "pad": "x" * 10})
            backup = path.with_name("calls.jsonl.1")
            self.assertTrue(backup.exists())
            self.assertLessEqual(path.stat().st_size, 50)
            last = json.loads(path.read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual(last["i"], 4)


class HookTests(unittest.TestCase):
    def test_pre_call_stores_context_and_success_writes_line(self) -> None:
        import asyncio
        from datetime import datetime, timezone

        import opencode_session

        with tempfile.TemporaryDirectory() as tmp:
            hook = opencode_session.OpencodeSessionHook()
            hook._call_logger = CallLogger(Path(tmp) / "calls.jsonl")
            data = {
                "model": "fast",
                "messages": [{"role": "user", "content": "hi"}],
                "proxy_server_request": {"headers": {"x-opencode-session": "ses_1"}},
            }
            out = asyncio.run(hook.async_pre_call_hook(None, None, data, "completion"))
            ctx = out["metadata"][opencode_session.CONTEXT_KEY]
            self.assertEqual(ctx["session"], "ses_1")
            self.assertEqual(ctx["alias"], "fast")
            kwargs = {
                "standard_logging_object": {**PAYLOAD, "model_group": "fast"},
                "litellm_params": {"metadata": out["metadata"]},
            }
            start = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
            asyncio.run(hook.async_log_success_event(kwargs, None, start, start))
            line = json.loads((Path(tmp) / "calls.jsonl").read_text(encoding="utf-8"))
            self.assertEqual(line["session"], "ses_1")
            self.assertEqual(line["alias"], "fast")
            self.assertEqual(line["start"], "2026-12-10T12:00:00.000+00:00")

    def test_context_found_by_call_id_when_metadata_is_dropped(self) -> None:
        import asyncio

        import opencode_session

        with tempfile.TemporaryDirectory() as tmp:
            hook = opencode_session.OpencodeSessionHook()
            hook._call_logger = CallLogger(Path(tmp) / "calls.jsonl")
            data = {
                "model": "planner",
                "litellm_call_id": "call-xyz",
                "litellm_metadata": {},
                "proxy_server_request": {"headers": {"x-opencode-session": "ses_9"}},
            }
            asyncio.run(hook.async_pre_call_hook(None, None, data, "anthropic_messages"))
            self.assertIn(opencode_session.CONTEXT_KEY, data["litellm_metadata"])
            kwargs = {"standard_logging_object": {"litellm_call_id": "call-xyz", "model_group": "planner"}}
            asyncio.run(hook.async_log_success_event(kwargs, None, None, None))
            line = json.loads((Path(tmp) / "calls.jsonl").read_text(encoding="utf-8"))
            self.assertEqual((line["session"], line["alias"]), ("ses_9", "planner"))
            self.assertEqual(hook._contexts, {})

    def test_offpeak_from_model_group(self) -> None:
        self.assertTrue(build_record({"model_group": "executor@offpeak"}, {}, "success")["offpeak"])

    def test_failure_hook_never_raises(self) -> None:
        import asyncio

        import opencode_session

        hook = opencode_session.OpencodeSessionHook()
        hook._call_logger = None  # forces a fresh logger; bad kwargs must not raise
        asyncio.run(hook.async_log_failure_event({"standard_logging_object": "junk"}, None, object(), None))


if __name__ == "__main__":
    unittest.main()
