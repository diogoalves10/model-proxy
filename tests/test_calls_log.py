"""Tests for calls_log (logs/calls.jsonl records and rotation), incl. the auto alias fields."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from calls_log import CallLogger, build_record, short_error  # noqa: E402

AUTO_ROUTE = yaml.safe_load((Path(__file__).resolve().parent.parent / "profiles.yaml").read_text(encoding="utf-8"))["auto_route"]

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

    def test_auto_fields_and_fallback_compares_routed_tier(self) -> None:
        # auto rewritten to executor@offpeak: the answering group matches the
        # routed tier, so this is not a fallback, and tier/rule are recorded.
        ctx = {"session": "s", "alias": "auto", "routed": "executor@offpeak",
               "auto_tier": "executor", "auto_rule": "edit_words"}
        payload = {**PAYLOAD, "model_group": "executor@offpeak"}
        record = build_record(payload, ctx, "success")
        self.assertEqual(record["auto_tier"], "executor")
        self.assertEqual(record["auto_rule"], "edit_words")
        self.assertFalse(record["fallback"])
        self.assertTrue(record["offpeak"])
        # answering group differs from the routed tier: real fallback
        fell_back = build_record({**PAYLOAD, "model_group": "planner"}, ctx, "success")
        self.assertTrue(fell_back["fallback"])
        self.assertEqual(fell_back["auto_tier"], "executor")

    def test_non_auto_records_have_no_auto_fields(self) -> None:
        record = build_record(PAYLOAD, CONTEXT, "success")
        self.assertNotIn("auto_tier", record)
        self.assertNotIn("auto_rule", record)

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
        # The fresh logger must never touch the real logs/calls.jsonl default.
        fake = patch.object(opencode_session, "CallLogger")
        with fake as factory:
            factory.return_value.append = unittest.mock.Mock()
            asyncio.run(hook.async_log_failure_event({"standard_logging_object": "junk"}, None, object(), None))
            self.assertTrue(factory.called)
            self.assertEqual(factory.call_args, unittest.mock.call())
            self.assertTrue(factory.return_value.append.called)
            self.assertIs(hook._call_logger, factory.return_value)

    def test_auto_pre_call_resolves_before_offpeak(self) -> None:
        import asyncio

        import opencode_session

        offpeak = {"profile": "test", "offpeak_aliases": ["executor"], "peak": {"days": [], "hours": []},
                   "auto_route": AUTO_ROUTE}
        hook = opencode_session.OpencodeSessionHook()
        data = {
            "model": "auto",
            "messages": [{"role": "user", "content": "fix the login bug"}],
            "proxy_server_request": {"headers": {"x-opencode-session": "ses_auto"}},
        }
        with patch.object(opencode_session, "load_routing", return_value=offpeak), redirect_stdout(StringIO()) as out:
            result = asyncio.run(hook.async_pre_call_hook(None, None, data, "completion"))
        # auto -> executor (edit wording) -> executor@offpeak (off-peak, empty peak window)
        self.assertEqual(result["model"], "executor@offpeak")
        ctx = result["metadata"][opencode_session.CONTEXT_KEY]
        self.assertEqual(ctx["alias"], "auto")
        self.assertEqual(ctx["routed"], "executor@offpeak")
        self.assertEqual(ctx["auto_tier"], "executor")
        self.assertEqual(ctx["auto_rule"], "edit_words")
        self.assertIn("[auto] auto -> executor (rule: edit_words)", out.getvalue())

    def test_auto_never_logs_message_content(self) -> None:
        import asyncio

        import opencode_session

        secret = "SECRET-PT-XYZ-98765 fix the login bug"
        hook = opencode_session.OpencodeSessionHook()
        data = {
            "model": "auto",
            "messages": [{"role": "user", "content": secret}],
            "proxy_server_request": {"headers": {"x-opencode-session": "ses_auto"}},
        }
        out = StringIO()
        with patch.object(opencode_session, "load_routing", return_value={"auto_route": None}), redirect_stdout(out):
            asyncio.run(hook.async_pre_call_hook(None, None, data, "completion"))
        self.assertNotIn(secret, out.getvalue())
        self.assertNotIn("SECRET-PT-XYZ-98765", out.getvalue())
        self.assertIn("[auto] auto -> executor (rule: no_config)", out.getvalue())
        self.assertEqual(data["model"], "executor")

    def test_auto_router_error_falls_back_to_executor(self) -> None:
        import asyncio

        import opencode_session

        hook = opencode_session.OpencodeSessionHook()
        hook._auto_router = object()  # no decide(): must fall back, never raise
        data = {
            "model": "auto",
            "messages": [{"role": "user", "content": "Plan how to add a cache"}],
            "proxy_server_request": {"headers": {"x-opencode-session": "ses_err"}},
        }
        out = StringIO()
        with patch.object(opencode_session, "load_routing", return_value={}), redirect_stdout(out):
            asyncio.run(hook.async_pre_call_hook(None, None, data, "completion"))
        self.assertEqual(data["model"], "executor")
        text = out.getvalue()
        self.assertIn("[auto] error (AttributeError), using executor", text)
        self.assertNotIn("Plan how to add", text)  # only the exception type, never content

    def test_offpeak_error_logs_type_only(self) -> None:
        # Regression: the off-peak error line must print only the exception
        # type, never the exception text (which can carry request content).
        import asyncio

        import opencode_session

        hook = opencode_session.OpencodeSessionHook()
        secret = "SECRET-PEAK-XYZ-12345"
        data = {
            "model": "executor",
            "messages": [{"role": "user", "content": secret}],
            "proxy_server_request": {"headers": {"x-opencode-session": "ses_peakerr"}},
        }

        def boom(_model, _routing):
            raise RuntimeError(f"bad peak data {secret}")

        out = StringIO()
        with patch.object(opencode_session, "route", side_effect=boom), redirect_stdout(out):
            asyncio.run(hook.async_pre_call_hook(None, None, data, "completion"))
        text = out.getvalue()
        self.assertIn("[routing] error (RuntimeError), no swap", text)
        self.assertNotIn(secret, text)  # only the exception type, never content
        self.assertEqual(data["model"], "executor")  # no swap, request intact

    def test_auto_peak_keeps_plain_tier(self) -> None:
        import asyncio
        from datetime import datetime, timezone

        import opencode_session

        # 2026-12-10 is a Thursday; 02:00 UTC is inside the peak window.
        peak = {"profile": "test", "offpeak_aliases": ["executor"],
                "peak": {"days": ["thu"], "hours": [["01:00", "04:00"]]}, "auto_route": AUTO_ROUTE}
        hook = opencode_session.OpencodeSessionHook()
        data = {
            "model": "auto",
            "messages": [{"role": "user", "content": "fix the login bug"}],
            "proxy_server_request": {"headers": {"x-opencode-session": "ses_peak"}},
        }
        real_route = opencode_session.route
        fixed = datetime(2026, 12, 10, 2, 0, tzinfo=timezone.utc)
        with patch.object(opencode_session, "load_routing", return_value=peak), \
                patch.object(opencode_session, "route",
                             side_effect=lambda m, r: real_route(m, r, now=fixed)), \
                redirect_stdout(StringIO()):
            asyncio.run(hook.async_pre_call_hook(None, None, data, "completion"))
        self.assertEqual(data["model"], "executor")

    def test_non_auto_aliases_unchanged_by_hook(self) -> None:
        import asyncio

        import opencode_session

        for model in ("fast", "planner", "claude-sonnet-5-5", "muse-ember"):
            with self.subTest(model=model):
                hook = opencode_session.OpencodeSessionHook()
                data = {
                    "model": model,
                    "messages": [{"role": "user", "content": "hi"}],
                    "proxy_server_request": {"headers": {"x-opencode-session": "ses_plain"}},
                }
                with patch.object(opencode_session, "load_routing", return_value={}), redirect_stdout(StringIO()):
                    asyncio.run(hook.async_pre_call_hook(None, None, data, "completion"))
                self.assertEqual(data["model"], model)
                ctx = data["metadata"][opencode_session.CONTEXT_KEY]
                self.assertNotIn("auto_tier", ctx)
                self.assertNotIn("auto_rule", ctx)

    def test_auto_call_record_written_with_auto_fields(self) -> None:
        import asyncio

        import opencode_session

        with tempfile.TemporaryDirectory() as tmp:
            hook = opencode_session.OpencodeSessionHook()
            hook._call_logger = CallLogger(Path(tmp) / "calls.jsonl")
            data = {
                "model": "auto",
                "messages": [{"role": "user", "content": "fix the login bug"}],
                "proxy_server_request": {"headers": {"x-opencode-session": "ses_rec"}},
            }
            offpeak = {"profile": "test", "offpeak_aliases": ["executor"], "peak": {"days": [], "hours": []},
                       "auto_route": AUTO_ROUTE}
            with patch.object(opencode_session, "load_routing", return_value=offpeak), redirect_stdout(StringIO()):
                out = asyncio.run(hook.async_pre_call_hook(None, None, data, "completion"))
            kwargs = {
                "standard_logging_object": {**PAYLOAD, "model_group": "executor@offpeak"},
                "litellm_params": {"metadata": out["metadata"]},
            }
            asyncio.run(hook.async_log_success_event(kwargs, None, None, None))
            line = json.loads((Path(tmp) / "calls.jsonl").read_text(encoding="utf-8"))
            self.assertEqual(line["alias"], "auto")
            self.assertEqual(line["auto_tier"], "executor")
            self.assertEqual(line["auto_rule"], "edit_words")
            self.assertFalse(line["fallback"])


if __name__ == "__main__":
    unittest.main()
