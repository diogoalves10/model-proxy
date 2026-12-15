"""Tests for evalkit.client against a real loopback http.server.

No network beyond 127.0.0.1; the server is a ThreadingHTTPServer on an
ephemeral port with a scripted response queue. Sleeps are injected.
"""
import json
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))

from evalkit.client import (
    AuthError,
    HttpClient,
    RequestError,
    SetupError,
    TransientError,
    build_model_info_map,
    conflicts,
    name_targets,
    normalize_served_name,
    redact,
    resolve_model_info,
    served_equal,
    validate_base_url,
)

TEST_KEY = "sk-testkey-1234567890"


class _ScriptedHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):  # silence test output
        pass

    def do_GET(self):
        self._handle()

    def do_POST(self):
        self._handle()

    def _handle(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        server = self.server
        with server.lock:
            server.hits += 1
            server.requests.append(
                {
                    "method": self.command,
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": body,
                }
            )
            step = server.queue.pop(0) if server.queue else {"status": 500, "body": b"no script"}
        delay = step.get("delay", 0)
        if delay:
            time.sleep(delay)
        payload = step.get("body", b"")
        if isinstance(payload, (dict, list)):
            payload = json.dumps(payload).encode("utf-8")
        elif isinstance(payload, str):
            payload = payload.encode("utf-8")
        try:
            self.send_response(step.get("status", 200))
            # Case-insensitive lookup in the client tolerates any casing;
            # emit the canonical header names LiteLLM is documented to use.
            for name, value in step.get("headers", {}).items():
                self.send_header(name, value)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if payload:
                self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass  # client already timed out and went away


def _ok_body(content="hello", model="openai/gpt-x", extra=None):
    body = {
        "id": "chatcmpl-1",
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
    }
    if extra:
        body.update(extra)
    return body


class LoopbackServerCase(unittest.TestCase):
    def setUp(self):
        self.sleeps = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _ScriptedHandler)
        self.server.queue = []
        self.server.hits = 0
        self.server.requests = []
        self.server.lock = threading.Lock()
        # daemon_threads/block_on_close: lingering slow handlers must not
        # block shutdown; small poll interval keeps tearDown fast.
        self.server.daemon_threads = True
        self.server.block_on_close = False
        self.thread = threading.Thread(
            target=lambda: self.server.serve_forever(poll_interval=0.02),
            daemon=True,
        )
        self.thread.start()
        port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def make_client(self, **kw):
        kw.setdefault("sleep", self.sleeps.append)
        kw.setdefault("jitter", lambda: 0)
        return HttpClient(self.base_url, api_key=TEST_KEY, **kw)

    def script(self, *steps):
        self.server.queue.extend(steps)

    def last_request_body(self):
        raw = self.server.requests[-1]["body"]
        return json.loads(raw.decode("utf-8"))


class OkResponseTests(LoopbackServerCase):
    def test_ok_parsing_tokens_cost_latency_no_served_without_header(self):
        # The body "model" is only the alias asked for: with no
        # x-litellm-model-name header and no id map the served model
        # is unknown (None), never the body value.
        self.script(
            {
                "status": 200,
                "body": _ok_body("answer here"),
                "headers": {"x-litellm-response-cost": "0.0042"},
            }
        )
        resp = self.make_client().complete([{"role": "user", "content": "hi"}], "alias-x")
        self.assertEqual(resp.content, "answer here")
        self.assertEqual(resp.prompt_tokens, 11)
        self.assertEqual(resp.completion_tokens, 7)
        self.assertEqual(resp.cost, 0.0042)
        self.assertFalse(resp.cost_unknown)
        self.assertGreaterEqual(resp.latency_s, 0)
        self.assertEqual(resp.retry_count, 0)
        self.assertEqual(resp.retry_wait_s, 0.0)
        self.assertIsNone(resp.served_model)
        self.assertEqual(resp.finish_reason, "stop")
        self.assertEqual(resp.model_requested, "alias-x")
        self.assertEqual(resp.tool_calls, [])
        self.assertEqual(self.server.hits, 1)
        # Session header only when provided, auth header present.
        headers = self.server.requests[-1]["headers"]
        self.assertEqual(headers.get("authorization"), f"Bearer {TEST_KEY}")
        self.assertNotIn("x-opencode-session", headers)

    def test_session_header_sent_when_provided(self):
        self.script({"status": 200, "body": _ok_body()})
        self.make_client().complete(
            [{"role": "user", "content": "hi"}], "m", session_id="eval-run-abc"
        )
        self.assertEqual(
            self.server.requests[-1]["headers"].get("x-opencode-session"),
            "eval-run-abc",
        )
        self.assertEqual(
            self.server.requests[-1]["headers"].get("authorization"),
            f"Bearer {TEST_KEY}",
        )

    def test_none_content_becomes_empty_string(self):
        body = _ok_body()
        body["choices"][0]["message"]["content"] = None
        self.script({"status": 200, "body": body})
        resp = self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        self.assertEqual(resp.content, "")

    def test_tool_calls_raw_arguments_kept(self):
        body = _ok_body(content=None)
        body["choices"][0]["message"]["tool_calls"] = [
            {
                "id": "call_1",
                "type": "function",
                "function": {"name": "read_file", "arguments": '{"path": "a.py"}'},
            },
            {
                "id": "call_2",
                "type": "function",
                "function": {"name": "list_files", "arguments": {"unused": 1}},
            },
        ]
        self.script({"status": 200, "body": body})
        resp = self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        self.assertEqual(len(resp.tool_calls), 2)
        self.assertEqual(resp.tool_calls[0]["id"], "call_1")
        self.assertEqual(resp.tool_calls[0]["name"], "read_file")
        self.assertEqual(resp.tool_calls[0]["arguments"], '{"path": "a.py"}')
        self.assertIn("unused", resp.tool_calls[1]["arguments"])

    def test_missing_usage_defaults_zero(self):
        body = _ok_body()
        del body["usage"]
        self.script({"status": 200, "body": body})
        resp = self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        self.assertEqual(resp.prompt_tokens, 0)
        self.assertEqual(resp.completion_tokens, 0)

    def test_served_model_from_name_header_not_body(self):
        self.script(
            {
                "status": 200,
                "body": _ok_body(model="alias-x"),
                "headers": {"x-litellm-model-name": "opencode_go/step-5"},
            }
        )
        resp = self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        self.assertEqual(resp.served_model, "opencode_go/step-5")

    def test_served_model_from_id_header_via_model_info(self):
        # x-litellm-model-id is an internal id; the id map from
        # /v1/model/info (model_info.id -> litellm_params.model)
        # resolves it. Without a map entry the served model is None.
        payload = {
            "data": [
                {
                    "model_name": "alias-x",
                    "litellm_params": {"model": "opencode_go/step-5"},
                    "model_info": {"id": "internal-42"},
                }
            ]
        }
        self.script({"status": 200, "body": payload})
        http_client = self.make_client()
        http_client.fetch_model_info()
        self.script(
            {
                "status": 200,
                "body": _ok_body(model="alias-x"),
                "headers": {"x-litellm-model-id": "internal-42"},
            }
        )
        resp = http_client.complete([{"role": "user", "content": "hi"}], "m")
        self.assertEqual(resp.served_model, "opencode_go/step-5")

    def test_served_model_id_header_without_map_is_none(self):
        self.script(
            {
                "status": 200,
                "body": _ok_body(model="alias-x"),
                "headers": {"x-litellm-model-id": "internal-42"},
            }
        )
        resp = self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        self.assertIsNone(resp.served_model)


class CostHeaderTests(LoopbackServerCase):
    def test_missing_cost_header_unknown(self):
        self.script({"status": 200, "body": _ok_body()})
        resp = self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        self.assertIsNone(resp.cost)
        self.assertTrue(resp.cost_unknown)

    def test_cost_none_string_unknown(self):
        self.script(
            {"status": 200, "body": _ok_body(), "headers": {"x-litellm-response-cost": "None"}}
        )
        resp = self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        self.assertIsNone(resp.cost)
        self.assertTrue(resp.cost_unknown)

    def test_cost_zero_is_known(self):
        self.script(
            {"status": 200, "body": _ok_body(), "headers": {"x-litellm-response-cost": "0"}}
        )
        resp = self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        self.assertEqual(resp.cost, 0.0)
        self.assertFalse(resp.cost_unknown)

    def test_cost_garbage_unknown(self):
        self.script(
            {"status": 200, "body": _ok_body(), "headers": {"x-litellm-response-cost": "n/a"}}
        )
        resp = self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        self.assertIsNone(resp.cost)
        self.assertTrue(resp.cost_unknown)


class RetryTests(LoopbackServerCase):
    def test_429_then_200_retry_after_zero(self):
        self.script(
            {"status": 429, "body": {"error": "slow down"}, "headers": {"Retry-After": "0"}},
            {"status": 200, "body": _ok_body("recovered")},
        )
        resp = self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        self.assertEqual(resp.content, "recovered")
        self.assertEqual(resp.retry_count, 1)
        self.assertEqual(resp.retry_wait_s, 0.0)
        self.assertEqual(self.sleeps, [0.0])
        self.assertEqual(self.server.hits, 2)
        self.assertGreaterEqual(resp.latency_s, 0)

    def test_retry_after_capped_at_60(self):
        self.script(
            {"status": 503, "body": "busy", "headers": {"Retry-After": "120"}},
            {"status": 200, "body": _ok_body()},
        )
        resp = self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        self.assertEqual(self.sleeps, [60.0])
        self.assertEqual(resp.retry_wait_s, 60.0)

    def test_exponential_backoff_without_retry_after(self):
        self.script(
            {"status": 500, "body": "boom"},
            {"status": 502, "body": "boom"},
            {"status": 200, "body": _ok_body()},
        )
        resp = self.make_client(retries=3).complete(
            [{"role": "user", "content": "hi"}], "m"
        )
        self.assertEqual(self.sleeps, [1.0, 2.0])
        self.assertEqual(resp.retry_count, 2)
        self.assertEqual(resp.retry_wait_s, 3.0)

    def test_broken_json_then_ok_retried(self):
        self.script(
            {"status": 200, "body": "this is not json"},
            {"status": 200, "body": _ok_body("fixed")},
        )
        resp = self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        self.assertEqual(resp.content, "fixed")
        self.assertEqual(resp.retry_count, 1)
        self.assertEqual(self.server.hits, 2)

    def test_empty_body_then_ok_retried(self):
        self.script(
            {"status": 200, "body": b""},
            {"status": 200, "body": _ok_body()},
        )
        resp = self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        self.assertEqual(resp.retry_count, 1)

    def test_transient_exhaustion(self):
        self.script(*([{"status": 500, "body": "always broken"}] * 3))
        client = self.make_client(retries=2)
        with self.assertRaises(TransientError) as ctx:
            client.complete([{"role": "user", "content": "hi"}], "m")
        self.assertEqual(ctx.exception.retry_count, 2)
        self.assertEqual(ctx.exception.retry_wait_s, 3.0)
        self.assertEqual(self.server.hits, 3)  # retries + 1 attempts

    def test_timeout_transient(self):
        self.script(
            {"status": 200, "body": _ok_body(), "delay": 1.0},
            {"status": 200, "body": _ok_body(), "delay": 1.0},
        )
        client = self.make_client(retries=1, timeout=0.3)
        with self.assertRaises(TransientError) as ctx:
            client.complete([{"role": "user", "content": "hi"}], "m")
        self.assertEqual(ctx.exception.retry_count, 1)
        self.assertEqual(self.server.hits, 2)


class ErrorTests(LoopbackServerCase):
    def test_400_not_retried(self):
        self.script({"status": 400, "body": {"error": "bad request"}})
        with self.assertRaises(RequestError) as ctx:
            self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        self.assertEqual(ctx.exception.status, 400)
        self.assertEqual(self.server.hits, 1)

    def test_401_auth_error_single_hit(self):
        self.script({"status": 401, "body": {"error": "unauthorized"}})
        with self.assertRaises(AuthError) as ctx:
            self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        self.assertEqual(ctx.exception.status, 401)
        self.assertEqual(self.server.hits, 1)

    def test_403_auth_error(self):
        self.script({"status": 403, "body": {"error": "forbidden"}})
        with self.assertRaises(AuthError):
            self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        self.assertEqual(self.server.hits, 1)

    def test_key_never_in_error_strings(self):
        leaky = f"failed with key {TEST_KEY} and Bearer {TEST_KEY} sk-another-secret-99"
        self.script({"status": 400, "body": leaky})
        with self.assertRaises(RequestError) as ctx:
            self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        text = str(ctx.exception)
        self.assertNotIn(TEST_KEY, text)
        self.assertNotIn("sk-testkey", text)
        self.assertNotIn("sk-another", text)
        self.assertIn("sk-***", text)
        self.assertIn("Bearer ***", text)

    def test_key_never_in_transient_errors(self):
        leaky = f"oops {TEST_KEY}"
        self.script(*([{"status": 500, "body": leaky}] * 2))
        with self.assertRaises(TransientError) as ctx:
            self.make_client(retries=1).complete(
                [{"role": "user", "content": "hi"}], "m"
            )
        self.assertNotIn(TEST_KEY, str(ctx.exception))


class RequestShapeTests(LoopbackServerCase):
    def test_temperature_omitted_by_default(self):
        self.script({"status": 200, "body": _ok_body()})
        self.make_client().complete([{"role": "user", "content": "hi"}], "m")
        body = self.last_request_body()
        self.assertNotIn("temperature", body)
        self.assertEqual(body["max_tokens"], 16000)
        self.assertEqual(body["model"], "m")
        self.assertNotIn("tools", body)

    def test_temperature_present_when_set(self):
        self.script({"status": 200, "body": _ok_body()})
        self.make_client(temperature=0.2).complete(
            [{"role": "user", "content": "hi"}], "m"
        )
        self.assertEqual(self.last_request_body()["temperature"], 0.2)

    def test_tools_sent_with_auto_choice(self):
        self.script({"status": 200, "body": _ok_body()})
        tools = [{"type": "function", "function": {"name": "read_file", "parameters": {}}}]
        self.make_client().complete(
            [{"role": "user", "content": "hi"}], "m", tools=tools
        )
        body = self.last_request_body()
        self.assertEqual(body["tools"], tools)
        self.assertEqual(body["tool_choice"], "auto")

    def test_max_tokens_custom(self):
        self.script({"status": 200, "body": _ok_body()})
        self.make_client(max_tokens=512).complete(
            [{"role": "user", "content": "hi"}], "m"
        )
        self.assertEqual(self.last_request_body()["max_tokens"], 512)


class ValidationTests(unittest.TestCase):
    def test_loopback_hosts_accepted(self):
        for url in (
            "http://127.0.0.1:4000",
            "http://localhost:4000",
            "http://[::1]:4000",
            "https://127.0.0.1",
        ):
            self.assertTrue(validate_base_url(url))

    def test_non_loopback_rejected(self):
        for url in (
            "http://example.com",
            "https://8.8.8.8",
            "http://192.168.1.5:4000",
            "ftp://127.0.0.1:4000",
            "http://user:pass@127.0.0.1:4000",
            "",
            "not a url",
        ):
            with self.assertRaises(SetupError, msg=url):
                validate_base_url(url)

    def test_client_rejects_non_loopback_base(self):
        with self.assertRaises(SetupError):
            HttpClient("http://example.com", api_key=TEST_KEY)

    def test_missing_key_setup_error(self):
        import os

        old = os.environ.pop("LITELLM_MASTER_KEY", None)
        try:
            with self.assertRaises(SetupError):
                HttpClient("http://127.0.0.1:4000")
            with self.assertRaises(SetupError):
                HttpClient("http://127.0.0.1:4000", api_key="   ")
        finally:
            if old is not None:
                os.environ["LITELLM_MASTER_KEY"] = old

    def test_redact_patterns_and_cap(self):
        text = f"key={TEST_KEY} Bearer abc.def sk-1234567890 " + "x" * 500
        out = redact(text, TEST_KEY)
        self.assertNotIn(TEST_KEY, out)
        self.assertNotIn("sk-1234", out)
        self.assertLessEqual(len(out), 300)
        self.assertTrue(out.startswith("key=***"))


_INFO_PAYLOAD = {
    "data": [
        {
            "model_name": "alias-fast",
            "litellm_params": {"model": "openai/GPT-Alpha"},
        },
        {
            "model_name": "alias-smart",
            "litellm_params": {"model": "anthropic/claude-beta"},
        },
        {
            "model_name": "deepseek-v3",
            "litellm_params": {"model": "deepseek/deepseek-v3"},
        },
    ]
}


class ModelInfoUnitTests(unittest.TestCase):
    def test_normalize_strips_provider_and_case(self):
        self.assertEqual(normalize_served_name("OpenAI/GPT-Alpha"), "gpt-alpha")
        self.assertEqual(normalize_served_name("  GPT-Alpha "), "gpt-alpha")
        self.assertEqual(normalize_served_name("a/b/c"), "b/c")
        self.assertEqual(normalize_served_name(""), "")
        self.assertEqual(normalize_served_name(None), "")

    def test_served_equal(self):
        self.assertTrue(served_equal("openai/GPT-X", "gpt-x"))
        self.assertFalse(served_equal("gpt-x", "gpt-y"))
        self.assertFalse(served_equal("", ""))

    def test_conflicts(self):
        self.assertTrue(conflicts({"gpt-x"}, {"openai/GPT-X"}))
        self.assertFalse(conflicts({"gpt-x"}, {"gpt-y"}))
        self.assertFalse(conflicts(set(), {"gpt-x"}))
        self.assertFalse(conflicts({"gpt-x"}, set()))

    def test_build_map_and_targets(self):
        info = build_model_info_map(_INFO_PAYLOAD)
        # A name is known only if it is a proxy model_name: upstream
        # names and normalised names are NOT keys.
        self.assertEqual(set(info), {"alias-fast", "alias-smart", "deepseek-v3"})
        self.assertEqual(name_targets("alias-fast", info), {"gpt-alpha"})
        self.assertEqual(name_targets("ALIAS-FAST", info), {"gpt-alpha"})
        self.assertEqual(name_targets("openai/gpt-alpha", info), set())
        self.assertEqual(name_targets("gpt-alpha", info), set())
        self.assertEqual(name_targets("alias-smart", info), {"claude-beta"})
        self.assertEqual(name_targets("deepseek-v3", info), {"deepseek-v3"})
        self.assertEqual(name_targets("unknown-model", info), set())

    def test_name_targets_includes_offpeak_group_when_present(self):
        payload = {
            "data": [
                {"model_name": "alias-fast", "litellm_params": {"model": "openai/GPT-Alpha"}},
                {"model_name": "alias-fast@offpeak", "litellm_params": {"model": "openai/GPT-Beta"}},
            ]
        }
        info = build_model_info_map(payload)
        # Targets of the group name plus of "<name>@offpeak".
        self.assertEqual(name_targets("alias-fast", info), {"gpt-alpha", "gpt-beta"})
        self.assertEqual(name_targets("alias-fast@offpeak", info), {"gpt-beta"})

    def test_build_map_malformed_entries_skipped(self):
        payload = {
            "data": [
                "junk",
                {"no_model_name": True},
                {"model_name": "ok", "litellm_params": {"model": "prov/OK-1"}},
            ]
        }
        info = build_model_info_map(payload)
        self.assertEqual(name_targets("ok", info), {"ok-1"})
        self.assertEqual(build_model_info_map(None), {})
        self.assertEqual(build_model_info_map({"data": "nope"}), {})

    def test_resolve_unknown_name_setup_error(self):
        class FakeClient:
            def __init__(self, payload):
                self._payload = payload

            def fetch_model_info(self):
                return self._payload

        with self.assertRaises(SetupError):
            resolve_model_info(FakeClient(_INFO_PAYLOAD), ["alias-fast", "nope"])
        info = resolve_model_info(FakeClient(_INFO_PAYLOAD), ["alias-fast"])
        self.assertEqual(name_targets("alias-fast", info), {"gpt-alpha"})


class ModelInfoHttpTests(LoopbackServerCase):
    def test_fetch_model_info_over_http(self):
        self.assertEqual(self.server.hits, 0)
        self.script({"status": 200, "body": _INFO_PAYLOAD})
        client = self.make_client()
        info = resolve_model_info(client, ["alias-fast", "alias-smart", "deepseek-v3"])
        self.assertEqual(name_targets("alias-fast", info), {"gpt-alpha"})
        self.assertTrue(conflicts({"gpt-alpha"}, name_targets("alias-fast", info)))
        self.assertFalse(conflicts({"gpt-alpha"}, name_targets("alias-smart", info)))
        self.assertEqual(self.server.requests[-1]["path"], "/v1/model/info")
        self.assertEqual(
            self.server.requests[-1]["headers"].get("authorization"),
            f"Bearer {TEST_KEY}",
        )

    def test_model_info_unknown_name_raises(self):
        self.script({"status": 200, "body": _INFO_PAYLOAD})
        with self.assertRaises(SetupError):
            resolve_model_info(self.make_client(), ["not-a-model"])


if __name__ == "__main__":
    unittest.main()
