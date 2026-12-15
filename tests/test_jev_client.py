"""Tests for jev_client.py (optional Jev classifier) and its hook wiring.

Fake transports only: no network. The gating tests fail loudly if a network
call is attempted while Jev is off or keyless, and the adapter tests pin the
(UNVERIFIED) payload/response shapes in jev_client.py.
"""

from __future__ import annotations

import copy
import json
import math
import os
import sys
import threading
import time
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import jev_client  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
AUTO_ROUTE = yaml.safe_load((ROOT / "profiles.yaml").read_text(encoding="utf-8"))["auto_route"]
JEV_ON = copy.deepcopy(AUTO_ROUTE)
JEV_ON["jev"] = {"enabled": True, "limit_chars": 500, "timeout_ms": 300,
                 "min_confidence": 0.7, "failure_threshold": 5, "cooldown_seconds": 60}


class FakeClock:
    def __init__(self, start=1000.0):
        self.now = float(start)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class Recorder:
    """Fake transport: records calls, returns a canned body or raises."""

    def __init__(self, body=None, exc=None, clock=None, delay=0.0):
        self.body = body
        self.exc = exc
        self.clock = clock
        self.delay = delay
        self.calls = []

    def __call__(self, url, payload, api_key, timeout_seconds):
        self.calls.append((url, payload, api_key, timeout_seconds))
        if self.clock is not None and self.delay:
            self.clock.advance(self.delay)
        if self.exc is not None:
            raise self.exc
        return self.body


def body(task_type, confidence=0.9, **extra):
    answers = {"task_type": {"value": task_type, "confidence": confidence}}
    answers.update(extra)
    return {"answers": answers}


class GatingTests(unittest.TestCase):
    def test_disabled_makes_no_network_call(self):
        rec = Recorder(body("plan"))
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        cfg = copy.deepcopy(AUTO_ROUTE)  # shipped jev.enabled is false
        self.assertEqual(client.classify(cfg, "hello", 3, 100), (None, "rules"))
        self.assertEqual(rec.calls, [])

    def test_enabled_without_key_makes_no_network_call(self):
        rec = Recorder(body("plan"))
        client = jev_client.JevClient(transport=rec, clock=FakeClock())  # no api_key arg
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(client.classify(JEV_ON, "hello", 3, 100), (None, "rules"))
        self.assertEqual(rec.calls, [])

    def test_no_jev_block_makes_no_network_call(self):
        rec = Recorder(body("plan"))
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        cfg = {k: v for k, v in copy.deepcopy(AUTO_ROUTE).items() if k != "jev"}
        self.assertEqual(client.classify(cfg, "hello", 3, 100), (None, "rules"))
        self.assertEqual(rec.calls, [])

    def test_junk_config_makes_no_network_call(self):
        rec = Recorder(body("plan"))
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        for junk in (None, "x", 42, [], {"jev": "junk"}, {"jev": {"enabled": "yes"}}):
            self.assertEqual(client.classify(junk, "hello", 1, 1), (None, "rules"))
        self.assertEqual(rec.calls, [])

    def test_non_string_or_blank_input_makes_no_network_call(self):
        """Review fix 3: refuse before admission, never send an empty summary."""
        rec = Recorder(body("plan"))
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        for bad in (12345, None, "", "   ", [], {}, b"bytes"):
            with self.subTest(bad=bad):
                self.assertEqual(client.classify(JEV_ON, bad, 1, 1), (None, "rules"))
        self.assertEqual(rec.calls, [])
        # Nothing was admitted, so no breaker slot is held or burned.
        self.assertEqual(client._inflight, 0)
        self.assertEqual(client._failures, 0)
        self.assertIsNone(client._opened_until)
        # A valid string right after still classifies normally.
        self.assertEqual(client.classify(JEV_ON, "hello", 1, 1), ("planner", "jev"))
        self.assertEqual(len(rec.calls), 1)

    def test_jev_enabled_helper(self):
        self.assertTrue(jev_client.jev_enabled(JEV_ON, api_key="k"))
        # No key arg: must not depend on the ambient environment (a machine
        # with JEV_API_KEY exported would otherwise fail spuriously).
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(jev_client.jev_enabled(JEV_ON))
            with patch.dict(os.environ, {"JEV_API_KEY": "env-key"}, clear=False):
                self.assertTrue(jev_client.jev_enabled(JEV_ON))
        self.assertFalse(jev_client.jev_enabled(copy.deepcopy(AUTO_ROUTE), api_key="k"))
        self.assertFalse(jev_client.jev_enabled(None, api_key="k"))
        with patch.dict(os.environ, {"JEV_API_KEY": "  "}, clear=False):
            self.assertFalse(jev_client.jev_enabled(JEV_ON))

    def test_key_from_environment_is_sent(self):
        rec = Recorder(body("execute"))
        client = jev_client.JevClient(transport=rec, clock=FakeClock())
        with patch.dict(os.environ, {"JEV_API_KEY": "env-key"}, clear=False):
            self.assertEqual(client.classify(JEV_ON, "fix it", 2, 10), ("executor", "jev"))
        self.assertEqual(rec.calls[0][2], "env-key")


class QuotedCredentialRegressionTests(unittest.TestCase):
    """Review point 1: quoted credentials must not pass unchanged."""

    def test_quoted_credentials_are_masked(self):
        cases = (
            ('{"api_key": "abcdefghij123456"}', "abcdefghij123456"),
            ("'api_key': 'abcdefghij123456'", "abcdefghij123456"),
            ('"secret": "hunter2"', "hunter2"),
            ('"password" is "hunter2"', "hunter2"),
        )
        for text, secret in cases:
            with self.subTest(text=text):
                out = jev_client.redact(text, 500)
                self.assertNotIn(secret, out)
                self.assertIn("[redacted]", out)


class LooseSecretTests(unittest.TestCase):
    """Forms found in review: the value itself must be absent."""

    def test_values_are_absent(self):
        cases = {
            "a senha e morango123": "morango123",
            "minha senha \u00e9 morango123 ok": "morango123",
            "secret-code is abcdefghij": "abcdefghij",
            "my_password_is_hunter2 please help": "hunter2",
            '{"password": "correct horse battery"}': "horse",
            "password 'correct horse battery' fails": "battery",
            "use Zx81kQ0pLm44TtRr9aBc here": "Zx81kQ0pLm44TtRr9aBc",
        }
        for text, value in cases.items():
            with self.subTest(text=text):
                self.assertNotIn(value, jev_client.redact(text, 500))

    def test_ordinary_prose_survives(self):
        for text in (
            "design the authentication architecture for three services",
            "fix the tokenizer and the passwords page",
            "rename get_user_profile_by_identifier_number in all files",
        ):
            with self.subTest(text=text):
                self.assertEqual(jev_client.redact(text, 500), text)


class RedactionWindowRegressionTests(unittest.TestCase):
    """Review point 2: bounded window, no leak across the cut, linear time."""

    def test_adversarial_200kb_inputs_are_fast(self):
        adversarial = (
            ("foo bar\\", "foo bar\\" * 25000),          # ~200 KB
            ("a b/", "a b/" * 50000),                    # ~200 KB
            ("C:\\a b ", "C:\\a b " * 28571),            # ~200 KB
        )
        for label, text in adversarial:
            with self.subTest(label=label):
                self.assertGreaterEqual(len(text), 190_000)
                start = time.perf_counter()
                out = jev_client.redact(text, 500)
                elapsed = time.perf_counter() - start
                self.assertLess(elapsed, 0.1, (label, elapsed))
                self.assertLessEqual(len(out), 500)

    def test_secret_crossing_the_window_boundary_does_not_leak(self):
        # limit 500 -> window is 6*500 = 3000 chars. Place a secret so the
        # window cut lands in the middle of its token; the partial token
        # must be dropped whole, never leaked.
        secret = "hunter2secretvalue99"
        prefix = "filler " * 430  # 3010 chars of filler before the secret
        text = prefix + "password is " + secret + " tail words here"
        self.assertGreater(len(prefix), 3000)
        out = jev_client.redact(text, 500)
        # Neither the whole secret nor any prefix of it survives.
        for n in (len(secret), 12, 8, 6):
            self.assertNotIn(secret[:n], out)

    def test_boundary_secret_with_keyword_after_cut_does_not_leak(self):
        # Secret whose value straddles the window edge, keyword inside.
        secret = "abcdefghij1234567890"
        text = "x" * 2990 + " password is " + secret + " end"
        out = jev_client.redact(text, 500)
        self.assertNotIn(secret, out)
        self.assertNotIn("abcdefghij", out)


class PayloadAndPrivacyTests(unittest.TestCase):
    def test_payload_sends_only_the_summary(self):
        rec = Recorder(body("plan"))
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        client.classify(JEV_ON, "Plan how to add a cache", 7, 12345)
        url, payload, _key, timeout = rec.calls[0]
        self.assertEqual(url, jev_client.API_URL)
        self.assertEqual(timeout, 0.3)
        self.assertEqual(payload["model"], "jev-latest")
        self.assertEqual(
            payload["state"],
            {"last_user_message": "Plan how to add a cache", "num_tools": 7, "context_tokens": 12345},
        )
        self.assertEqual(
            payload["questions"]["task_type"],
            {"type": "enum", "values": ["plan", "orchestrate", "execute", "trivial"]},
        )
        # No system prompt, tool result or file content can be in the payload:
        # state has exactly the three summary fields.
        self.assertEqual(set(payload["state"]), {"last_user_message", "num_tools", "context_tokens"})

    def test_redaction_masks_secrets_paths_and_emails(self):
        text = (
            "mail bob@example.com at C:\\Users\\alice\\proj\\secret.env "
            "Bearer abcdefgh12345678 sk-1234567890abcdef "
            "AKIA1234567890ABCDEF https://user:hunter2@example.com/x "
            "~/notes/private.txt and plain words"
        )
        out = jev_client.redact(text, 500)
        for forbidden in (
            "bob@example.com", "C:\\Users\\alice", "alice", "proj",
            "abcdefgh12345678", "sk-1234567890abcdef", "AKIA1234567890ABCDEF",
            "hunter2", "~/notes", "@example.com",
        ):
            self.assertNotIn(forbidden, out)
        self.assertIn("plain words", out)
        self.assertIn("and plain words", out)  # sanity: non-secret text survives
        self.assertIn("[email]", out)
        self.assertIn("[path]", out)
        self.assertIn("[redacted]", out)

    def test_redaction_posix_and_forward_slash_windows_paths(self):
        out = jev_client.redact(
            "/home/alice/project/.env and /Users/bob/code/x.py done", 500)
        self.assertNotIn("alice", out)
        self.assertNotIn("bob", out)
        self.assertNotIn(".env", out)
        self.assertEqual(out, "[path] and [path] done")
        out = jev_client.redact("code at C:/Users/alice/proj/secret.env end", 500)
        self.assertNotIn("alice", out)
        self.assertNotIn("secret.env", out)
        self.assertEqual(out, "code at [path] end")
        out = jev_client.redact("open /etc/passwd and /usr/bin/python3 now", 500)
        self.assertNotIn("passwd", out)
        self.assertNotIn("python3", out)

    def test_redaction_windows_path_segment_with_space(self):
        out = jev_client.redact(r"C:\Users\Alice Smith\secret.txt", 500)
        self.assertNotIn("Alice", out)
        self.assertNotIn("Smith", out)
        self.assertNotIn("secret.txt", out)
        self.assertEqual(out, "[path]")
        out = jev_client.redact(
            r"C:\Users\Alice Smith\secret.txt and more words here", 500)
        self.assertNotIn("Alice", out)
        self.assertNotIn("Smith", out)
        self.assertNotIn("secret.txt", out)
        self.assertIn("and more words here", out)

    def test_redaction_home_paths(self):
        out = jev_client.redact("~/notes/private.txt and plain words", 500)
        self.assertNotIn("notes", out)
        self.assertNotIn("private.txt", out)
        self.assertIn("and plain words", out)
        out = jev_client.redact("~bob/code/x.py end", 500)
        self.assertNotIn("bob", out)
        self.assertNotIn("x.py", out)
        self.assertIn("end", out)
        out = jev_client.redact("~alice/proj/a.py then prose here", 500)
        self.assertNotIn("alice", out)
        self.assertNotIn("a.py", out)

    def test_redaction_drive_less_windows_paths(self):
        out = jev_client.redact(r"Users\alice\secret.txt", 500)
        self.assertNotIn("alice", out)
        self.assertNotIn("secret.txt", out)
        self.assertEqual(out, "[path]")
        out = jev_client.redact(r"code in Users\alice\proj\x.py end", 500)
        self.assertNotIn("alice", out)
        self.assertNotIn("x.py", out)
        # The trailing prose word survives (the privacy boundary under test
        # is the path itself, not the following word).
        self.assertTrue(out.endswith("end") or out.endswith("[path]"), out)
        out = jev_client.redact("Users/alice/proj/secret.txt and plain", 500)
        self.assertNotIn("alice", out)
        self.assertNotIn("secret.txt", out)
        self.assertIn("and plain", out)
        # Ordinary prose is not a path.
        self.assertEqual(jev_client.redact("I use read/write and/or logic", 500),
                         "I use read/write and/or logic")
        self.assertEqual(jev_client.redact("on 2026/12/15 we met", 500),
                         "on 2026/12/15 we met")

    def test_redaction_more_than_ten_drive_less_paths(self):
        """Review fix: _mask_rel_paths stopped after 10 matches (leak).

        With more than 10 repetitions the 11th+ drive-less path passed
        through verbatim, sending ``alice`` / ``x.py`` / ``Users`` to Jev.
        Both the backslash and forward-slash forms must mask every copy.
        """
        for text in (r"Users\alice\x.py " * 15, "Users/alice/x.py " * 15):
            with self.subTest(text=text[:20]):
                out = jev_client.redact(text, 500)
                self.assertNotIn("alice", out)
                self.assertNotIn("x.py", out)
                self.assertNotIn("Users", out)
                self.assertNotIn("\\", out)
                self.assertGreaterEqual(out.count("[path]"), 15)

    def test_redaction_is_secret_forms(self):
        for text, forbidden in (
            ("password is hunter2", "hunter2"),
            ("my token is abcdefghijklmnop", "abcdefghijklmnop"),
            ("the password is hunter2 please", "hunter2"),
            ("api key is abcdefghijklmnop end", "abcdefghijklmnop"),
            ("access token is abcdefghijklmnop now", "abcdefghijklmnop"),
        ):
            out = jev_client.redact(text, 500)
            self.assertNotIn(forbidden, out, text)
            self.assertIn("[redacted]", out)
        self.assertEqual(jev_client.redact("password is hunter2", 500),
                         "password is [redacted]")
        # "key is ..." also masks, and existing "is" forms keep working.
        self.assertEqual(jev_client.redact("key is hunter2value", 500),
                         "key is [redacted]")

    def test_redaction_bare_keyword_value_secrets(self):
        # Bare "<keyword> <value>" forms (no =, : or "is") must not leak.
        for text, forbidden in (
            ("secret hunter2value", "hunter2value"),
            ("password hunter2", "hunter2"),
            ("token abcdefghij", "abcdefghij"),
            ("api_key abcdefghij", "abcdefghij"),
            ("minha senha hunter2value", "hunter2value"),
        ):
            out = jev_client.redact(text, 500)
            self.assertNotIn(forbidden, out, text)
            self.assertIn("[redacted]", out)
        # Review fix 1: the token after an explicit secret keyword is masked
        # regardless of digit/length (false positives like "secret sauce"
        # are preferable to leaks). The generic bare "key" stays prose.
        self.assertEqual(jev_client.redact("the secret sauce recipe", 500),
                         "the secret [redacted] recipe")
        self.assertEqual(jev_client.redact("the key thing is broken", 500),
                         "the key thing is broken")

    def test_bare_keyword_short_plain_values_are_masked(self):
        """Review fix 1: no digit / short value must not leak."""
        for text, value in (
            ("password hunter", "hunter"),
            ("password sunshine", "sunshine"),
            ("secret abcdefgh", "abcdefgh"),
            ("token abcdefgh", "abcdefgh"),
            ("senha morango", "morango"),
            ("api key abcdefgh", "abcdefgh"),
            ("access token abcdefgh", "abcdefgh"),
        ):
            with self.subTest(text=text):
                out = jev_client.redact(text, 500)
                self.assertNotIn(value, out)
                self.assertIn("[redacted]", out)
        self.assertEqual(jev_client.redact("password hunter", 500),
                         "password [redacted]")
        # "is" forms keep their single-mask shape (no double mask).
        self.assertEqual(jev_client.redact("password is hunter2", 500),
                         "password is [redacted]")
        self.assertEqual(jev_client.redact("api key is hunter2", 500),
                         "api key is [redacted]")

    def test_redaction_compound_secret_keywords_after_underscore(self):
        """Review fix: keyword after "_" must match (no leading \\b).

        "_" is a word character, so a \\b-anchored pattern can never match
        the keyword inside "client_secret=...", "JEV_API_KEY=...",
        "OPENCODE_API_KEY ..." or "refresh_token=..." -- those values went
        to Jev verbatim. Each case asserts the value itself is absent.
        """
        for text, secret in (
            ("client_secret=abcdef123456", "abcdef123456"),
            ("JEV_API_KEY=abcdefghij123456", "abcdefghij123456"),
            ("OPENCODE_API_KEY abcdefghij123456", "abcdefghij123456"),
            ("refresh_token=abcdefghij123456", "abcdefghij123456"),
            ("my_access_token abcdefghij123456", "abcdefghij123456"),
            ("client secret abcdefghij123456", "abcdefghij123456"),
            ("client_secret abcdefghij123456", "abcdefghij123456"),
            ("OPENCODE_API_KEY=abcdefghij123456", "abcdefghij123456"),
        ):
            with self.subTest(text=text):
                out = jev_client.redact(text, 500)
                self.assertNotIn(secret, out)
                self.assertIn("[redacted]", out)

    def test_redaction_glued_keywords_stay_prose(self):
        # Dropping the \b must not turn ordinary words ending in a keyword
        # ("tokenizer", "passwords", "monkey") into redactions: a separator
        # or whitespace must still follow the keyword.
        for text in (
            "tokenizer is great",
            "passwords are hard",
            "monkey business",
            "the key thing is broken",
        ):
            with self.subTest(text=text):
                self.assertEqual(jev_client.redact(text, 500), text)

    def test_redaction_stripe_style_keys(self):
        # Underscore Stripe-style keys are masked as standalone tokens.
        out = jev_client.redact("key sk_live_1234567890abcdef", 500)
        self.assertNotIn("sk_live_1234567890abcdef", out)
        self.assertNotIn("1234567890abcdef", out)
        self.assertIn("[redacted]", out)
        out = jev_client.redact("sk_live_1234567890abcdef", 500)
        self.assertNotIn("sk_live_1234567890abcdef", out)
        self.assertNotIn("1234567890abcdef", out)
        out = jev_client.redact("sk_test_1234567890abcdef", 500)
        self.assertNotIn("sk_test_1234567890abcdef", out)
        self.assertNotIn("1234567890abcdef", out)

    def test_redaction_unicode_email(self):
        addr = "jos\u00e9@example.com"
        out = jev_client.redact(addr, 500)
        self.assertNotIn(addr, out)
        self.assertIn("[email]", out)
        out = jev_client.redact("mail %s now" % addr, 500)
        self.assertNotIn(addr, out)
        self.assertIn("mail", out)
        self.assertIn("now", out)

    def test_redaction_email_without_dotted_tld(self):
        """Review fix 2: user@host without a dot must not leak."""
        for text in ("bob@localhost here", "mail alice@nas-home now",
                     "admin@intranet server", "root@db1 please"):
            with self.subTest(text=text):
                out = jev_client.redact(text, 500)
                self.assertNotIn("@", out)
                self.assertIn("[email]", out)
        self.assertEqual(jev_client.redact("bob@localhost here", 500),
                         "[email] here")
        # A bare "@" in prose (no user@host token) survives.
        self.assertEqual(jev_client.redact("meet @ noon", 500), "meet @ noon")

    def test_redaction_dot_relative_paths_without_extension(self):
        out = jev_client.redact("read ./secret and fix it", 500)
        self.assertNotIn("./secret", out)
        self.assertIn("and fix it", out)
        self.assertIn("[path]", out)
        out = jev_client.redact("./secret", 500)
        self.assertNotIn("secret", out)
        self.assertEqual(out, "[path]")
        out = jev_client.redact("../secret", 500)
        self.assertNotIn("secret", out)
        self.assertEqual(out, "[path]")
        # A slash without leading ./ or ../ is prose and is not masked.
        self.assertEqual(jev_client.redact("read/write", 500), "read/write")

    def test_redaction_cuts_to_limit_after_masking(self):
        out = jev_client.redact("word " * 1000, 500)
        self.assertLessEqual(len(out), 500)

    def test_summary_sent_is_redacted_and_cut(self):
        rec = Recorder(body("execute"))
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        client.classify(JEV_ON, "fix bob@example.com " + "x" * 2000, 1, 1)
        sent = rec.calls[0][1]["state"]["last_user_message"]
        self.assertLessEqual(len(sent), 500)
        self.assertNotIn("bob@example.com", sent)


class ResponseMappingTests(unittest.TestCase):
    def run_jev(self, canned, **kwargs):
        rec = Recorder(canned, clock=kwargs.pop("clock", None))
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        return client.classify(JEV_ON, "some request", 2, 100)

    def test_plan_and_orchestrate_map_to_planner(self):
        self.assertEqual(self.run_jev(body("plan")), ("planner", "jev"))
        self.assertEqual(self.run_jev(body("orchestrate")), ("planner", "jev"))

    def test_execute_maps_to_executor_and_trivial_to_fast(self):
        self.assertEqual(self.run_jev(body("execute")), ("executor", "jev"))
        self.assertEqual(self.run_jev(body("trivial")), ("fast", "jev"))

    def test_documented_field_shapes(self):
        # {"value": ...} dicts (the guessed shape) ...
        self.assertEqual(
            self.run_jev({"answers": {"task_type": {"value": "plan", "probability": 0.8}}}),
            ("planner", "jev"),
        )
        # ... and the body itself as the answers map when it carries a
        # confidence. A bare string (or a dict without confidence) is an
        # unknown answer and falls back to the rules (see the
        # missing-confidence test below).
        self.assertEqual(
            self.run_jev({"task_type": {"value": "plan", "confidence": 0.9}}),
            ("planner", "jev"),
        )
        self.assertEqual(self.run_jev({"answers": {"task_type": "execute"}}), (None, "rules"))
        self.assertEqual(self.run_jev({"task_type": "plan"}), (None, "rules"))

    def test_high_complexity_or_long_context_upgrades_to_planner(self):
        canned = body("execute", complexity={"value": "high"})
        self.assertEqual(self.run_jev(canned), ("planner", "jev"))
        canned = body("execute", needs_long_context={"value": True})
        self.assertEqual(self.run_jev(canned), ("planner", "jev"))

    def test_below_threshold_confidence_falls_back_to_rules(self):
        self.assertEqual(self.run_jev(body("plan", 0.69)), (None, "rules"))
        self.assertEqual(self.run_jev(body("plan", 0.7)), ("planner", "jev"))

    def test_missing_nan_inf_and_over_one_confidence_fall_back(self):
        # Missing confidence is unknown, never assumed to be 1.0.
        self.assertEqual(
            self.run_jev({"answers": {"task_type": {"value": "plan"}}}), (None, "rules"))
        for bad in (float("nan"), float("inf"), float("-inf"), 1.5, -0.1):
            self.assertEqual(self.run_jev(body("plan", bad)), (None, "rules"), bad)
        # Boundary values still work.
        self.assertEqual(self.run_jev(body("plan", 1.0)), ("planner", "jev"))
        self.assertEqual(self.run_jev(body("plan", 0.0)), (None, "rules"))

    def test_unknown_and_junk_bodies_fall_back_to_rules(self):
        for canned in (
            body("mystery"), body("Plan"), {"answers": {}}, {}, [], "nope", None,
            {"answers": {"task_type": {"value": "plan", "confidence": "high"}}},
            {"answers": {"task_type": {"value": "plan", "confidence": True}}},
            {"answers": {"task_type": None}},
        ):
            self.assertEqual(self.run_jev(canned), (None, "rules"), canned)


class FailureAndBreakerTests(unittest.TestCase):
    def test_transport_error_falls_back_to_rules(self):
        rec = Recorder(exc=RuntimeError("boom"))
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        self.assertEqual(client.classify(JEV_ON, "hello", 1, 1), (None, "rules"))
        self.assertEqual(len(rec.calls), 1)

    def test_slow_answer_over_300ms_falls_back(self):
        clock = FakeClock()
        rec = Recorder(body("plan"), clock=clock, delay=0.5)  # 500 ms > 300 ms
        client = jev_client.JevClient(transport=rec, clock=clock, api_key="k")
        self.assertEqual(client.classify(JEV_ON, "hello", 1, 1), (None, "rules"))

    def test_configured_smaller_timeout_is_enforced(self):
        """Review fix 4: timeout_ms=50, 120 ms on the clock must fall back."""
        cfg = copy.deepcopy(JEV_ON)
        cfg["jev"]["timeout_ms"] = 50
        clock = FakeClock()
        rec = Recorder(body("plan"), clock=clock, delay=0.12)  # 120 ms > 50 ms
        client = jev_client.JevClient(transport=rec, clock=clock, api_key="k")
        self.assertEqual(client.classify(cfg, "hello", 1, 1), (None, "rules"))
        self.assertEqual(len(rec.calls), 1)
        # Under the configured limit the same answer is accepted.
        clock2 = FakeClock()
        rec2 = Recorder(body("plan"), clock=clock2, delay=0.03)  # 30 ms <= 50 ms
        client2 = jev_client.JevClient(transport=rec2, clock=clock2, api_key="k")
        self.assertEqual(client2.classify(cfg, "hello", 1, 1), ("planner", "jev"))

    def test_timeout_ms_over_300_is_rejected_and_clamped(self):
        self.assertTrue(jev_client.validate_jev({"timeout_ms": 5000}))
        self.assertTrue(jev_client.validate_jev({"timeout_ms": 301}))
        self.assertEqual(jev_client.validate_jev({"timeout_ms": 300}), [])
        self.assertEqual(jev_client.validate_jev({"timeout_ms": 100}), [])
        # read_jev_config drops a value over the hard limit entirely.
        cfg = copy.deepcopy(JEV_ON)
        cfg["jev"]["timeout_ms"] = 5000
        self.assertNotIn("timeout_ms", jev_client.read_jev_config(cfg))
        # A >300 ms answer falls back even when the config asks for 5000 ms,
        # and the transport timeout handed out is clamped to 0.3 s.
        clock = FakeClock()
        rec = Recorder(body("plan"), clock=clock, delay=2.0)  # 2000 ms
        client = jev_client.JevClient(transport=rec, clock=clock, api_key="k")
        self.assertEqual(client.classify(cfg, "hello", 1, 1), (None, "rules"))
        self.assertEqual(rec.calls[0][3], 0.3)

    def test_breaker_is_thread_safe_under_concurrent_failures(self):
        # 40 threads fail at once against one shared client. Every failure
        # must be counted exactly once (no lost increments from racing
        # read-modify-write) and the breaker must open.
        clock = FakeClock()
        entered = []
        entered_lock = threading.Lock()

        def slow_fail(url, payload, api_key, timeout_seconds):
            with entered_lock:
                entered.append(1)
            raise RuntimeError("down")

        client = jev_client.JevClient(transport=slow_fail, clock=clock, api_key="k")
        cfg = copy.deepcopy(JEV_ON)
        cfg["jev"]["failure_threshold"] = 3
        cfg["jev"]["cooldown_seconds"] = 60
        results = []
        start = threading.Barrier(41)

        def worker():
            start.wait(timeout=10)
            results.append(client.classify(cfg, "hello", 1, 1))

        threads = [threading.Thread(target=worker) for _ in range(40)]
        for t in threads:
            t.start()
        start.wait(timeout=10)  # release all 40 workers together
        for t in threads:
            t.join(timeout=20)
        self.assertFalse(any(t.is_alive() for t in threads))
        self.assertEqual(len(results), 40)
        self.assertEqual(results, [(None, "rules")] * 40)
        self.assertGreaterEqual(client._failures, 3)
        self.assertIsNotNone(client._opened_until)
        # Atomic admission: only `failure_threshold` calls may be in flight as
        # failures at once; the rest are refused without touching the network.
        self.assertLessEqual(len(entered), 3)
        self.assertGreater(len(entered), 0)
        # Once the breaker is open, no new network call is made.
        seen = len(entered)
        self.assertEqual(client.classify(cfg, "hello", 1, 1), (None, "rules"))
        self.assertEqual(len(entered), seen)

    def test_breaker_skips_network_until_cooldown_then_retries(self):
        clock = FakeClock()
        rec = Recorder(exc=RuntimeError("down"))
        client = jev_client.JevClient(transport=rec, clock=clock, api_key="k")
        cfg = copy.deepcopy(JEV_ON)
        cfg["jev"]["failure_threshold"] = 2
        cfg["jev"]["cooldown_seconds"] = 30
        client.classify(cfg, "hello", 1, 1)
        client.classify(cfg, "hello", 1, 1)
        self.assertEqual(len(rec.calls), 2)
        # Breaker open: no further network calls.
        self.assertEqual(client.classify(cfg, "hello", 1, 1), (None, "rules"))
        self.assertEqual(len(rec.calls), 2)
        clock.advance(31)
        rec.exc = None
        rec.body = body("execute")
        self.assertEqual(client.classify(cfg, "hello", 1, 1), ("executor", "jev"))
        self.assertEqual(len(rec.calls), 3)

    def test_half_open_admits_a_single_probe_under_concurrency(self):
        clock = FakeClock()
        entered = []
        entered_lock = threading.Lock()
        release = threading.Event()

        def blocking_fail(url, payload, api_key, timeout_seconds):
            with entered_lock:
                entered.append(1)
            release.wait(timeout=10)
            raise RuntimeError("down")

        client = jev_client.JevClient(transport=blocking_fail, clock=clock, api_key="k")
        cfg = copy.deepcopy(JEV_ON)
        cfg["jev"]["failure_threshold"] = 1
        cfg["jev"]["cooldown_seconds"] = 30
        # Open the breaker with one failure, then move past the cooldown.
        release.set()
        self.assertEqual(client.classify(cfg, "hello", 1, 1), (None, "rules"))
        self.assertEqual(len(entered), 1)
        clock.advance(31)
        release.clear()
        results = []
        start = threading.Barrier(11)

        def worker():
            start.wait(timeout=10)
            results.append(client.classify(cfg, "hello", 1, 1))

        threads = [threading.Thread(target=worker) for _ in range(10)]
        for t in threads:
            t.start()
        start.wait(timeout=10)
        import time as _time
        _time.sleep(0.3)
        with entered_lock:
            probe_count = len(entered)
        release.set()
        for t in threads:
            t.join(timeout=20)
        self.assertFalse(any(t.is_alive() for t in threads))
        self.assertEqual(probe_count, 2)  # initial failure + exactly one probe
        self.assertEqual(len(entered), 2)
        self.assertEqual(results, [(None, "rules")] * 10)

    def test_success_resets_the_failure_count(self):
        clock = FakeClock()
        rec = Recorder(exc=RuntimeError("down"))
        client = jev_client.JevClient(transport=rec, clock=clock, api_key="k")
        cfg = copy.deepcopy(JEV_ON)
        cfg["jev"]["failure_threshold"] = 2
        client.classify(cfg, "hello", 1, 1)          # 1 failure
        rec.exc, rec.body = None, body("plan")
        client.classify(cfg, "hello", 1, 1)          # success resets
        rec.exc = RuntimeError("down")
        client.classify(cfg, "hello", 1, 1)          # 1 failure again
        rec.exc, rec.body = None, body("plan")
        self.assertEqual(client.classify(cfg, "hello", 1, 1), ("planner", "jev"))
        self.assertEqual(len(rec.calls), 4)          # breaker never opened


    def test_infinite_cooldown_is_dropped_and_breaker_recovers(self):
        cfg = copy.deepcopy(JEV_ON)
        cfg["jev"]["cooldown_seconds"] = float("inf")
        cfg["jev"]["failure_threshold"] = 1
        self.assertNotIn("cooldown_seconds", jev_client.read_jev_config(cfg))
        clock = FakeClock()
        rec = Recorder(exc=RuntimeError("down"))
        client = jev_client.JevClient(transport=rec, clock=clock, api_key="k")
        self.assertEqual(client.classify(cfg, "hello", 1, 1), (None, "rules"))
        clock.advance(10 ** 9)
        rec.exc, rec.body = None, body("execute")
        self.assertEqual(client.classify(cfg, "hello", 1, 1), ("executor", "jev"))
        self.assertEqual(len(rec.calls), 2)

    def test_negative_counts_are_clamped_to_zero(self):
        rec = Recorder(body("execute"))
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        client.classify(JEV_ON, "fix it", -5, -5)
        state = rec.calls[-1][1]["state"]
        self.assertEqual(state["num_tools"], 0)
        self.assertEqual(state["context_tokens"], 0)

    def test_hard_deadline_with_ignoring_transport(self):
        """Review point 3: a transport that ignores its timeout is cut off."""
        def sleeping(url, payload, api_key, timeout_seconds):
            time.sleep(2.0)  # ignores timeout_seconds entirely
            return body("plan")

        cfg = copy.deepcopy(JEV_ON)
        cfg["jev"]["timeout_ms"] = 300
        client = jev_client.JevClient(transport=sleeping, clock=time.monotonic, api_key="k")
        start = time.perf_counter()
        result = client.classify(cfg, "hello", 1, 1)
        elapsed = time.perf_counter() - start
        self.assertEqual(result, (None, "rules"))
        # Returned at about the 300 ms deadline, long before the 2 s sleep.
        self.assertLess(elapsed, 0.9, elapsed)
        self.assertGreaterEqual(elapsed, 0.25)

    def test_low_confidence_valid_answer_is_not_a_failure(self):
        """Review point 5: uncertain answers must not open the breaker."""
        rec = Recorder(body("plan", 0.1))  # valid, below min_confidence
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        cfg = copy.deepcopy(JEV_ON)
        cfg["jev"]["failure_threshold"] = 5
        for _ in range(7):  # five ordinary uncertain answers + two more
            self.assertEqual(client.classify(cfg, "hello", 1, 1), (None, "rules"))
        # No failures recorded: the breaker never opened, calls kept flowing.
        self.assertEqual(client._failures, 0)
        self.assertIsNone(client._opened_until)
        self.assertEqual(len(rec.calls), 7)
        # And a confident answer right after still works.
        rec.body = body("execute")
        self.assertEqual(client.classify(cfg, "hello", 1, 1), ("executor", "jev"))

    def test_outer_exception_releases_only_own_slot(self):
        """Review point 6: release exactly once, only when admitted."""
        # Clock calls: 1 = the other caller's admission, 2 = our admission,
        # 3 = the start time, after our slot is taken and before
        # _succeeded/_failed settle it. The third one raises.
        class ExplodingClock:
            def __init__(self):
                self.calls = 0

            def __call__(self):
                self.calls += 1
                if self.calls == 3:
                    raise RuntimeError("clock exploded")
                return 1000.0

        rec = Recorder(body("plan"))
        client = jev_client.JevClient(transport=rec, clock=ExplodingClock(), api_key="k")
        # Admit one other caller artificially to prove we do not free theirs.
        self.assertTrue(client._try_admit(5))
        self.assertEqual(client._inflight, 1)
        result = client.classify(JEV_ON, "hello", 1, 1)
        self.assertEqual(result, (None, "rules"))
        self.assertEqual(client._clock.calls, 3)  # failed after admission
        self.assertEqual(rec.calls, [])
        self.assertEqual(client._inflight, 1)  # the other caller's slot survives
        client._release()
        self.assertEqual(client._inflight, 0)

    def test_refused_caller_releases_nothing(self):
        """Review point 6 (refused path): no slot held, none freed."""
        clock = FakeClock()
        entered = []
        release = threading.Event()

        def blocking(url, payload, api_key, timeout_seconds):
            entered.append(1)
            release.wait(timeout=10)
            return body("execute")

        client = jev_client.JevClient(transport=blocking, clock=clock, api_key="k")
        cfg = copy.deepcopy(JEV_ON)
        cfg["jev"]["failure_threshold"] = 1
        cfg["jev"]["cooldown_seconds"] = 60
        # Fill the single slot with a blocking call.
        results = []
        worker = threading.Thread(
            target=lambda: results.append(client.classify(cfg, "hello", 1, 1)))
        worker.start()
        deadline = time.time() + 5
        while not entered and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(len(entered), 1)
        # Refused caller: breaker full. Its outer handler must free nothing.
        self.assertEqual(client.classify(cfg, "hello", 1, 1), (None, "rules"))
        self.assertEqual(client._inflight, 1)  # first caller's slot intact
        release.set()
        worker.join(timeout=10)
        self.assertFalse(worker.is_alive())
        self.assertEqual(results, [("executor", "jev")])
        self.assertEqual(client._inflight, 0)


class RedirectRefusalTests(unittest.TestCase):
    """Review point 7: redirects are refused, Authorization never forwarded."""

    def test_redirect_is_refused_and_not_followed(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                seen.append((self.path, self.headers.get("Authorization")))
                if self.path == "/target":
                    body = b'{"answers": {"task_type": {"value": "plan", "confidence": 0.9}}}'
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(302)
                    self.send_header("Location", "/target")
                    self.send_header("Content-Length", "0")
                    self.end_headers()

            def log_message(self, *args):  # silence test output
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{port}/redirect"
            with self.assertRaises(urllib.error.HTTPError):
                jev_client._default_transport(
                    url, {"ping": 1}, "secret-key-for-test", 2.0)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
        # The redirect target was never requested: the Authorization header
        # was not forwarded anywhere.
        self.assertEqual([p for p, _ in seen], ["/redirect"])
        self.assertEqual(seen[0][1], "Bearer secret-key-for-test")


class ValidateTests(unittest.TestCase):
    def test_shipped_block_is_valid(self):
        self.assertEqual(jev_client.validate_jev(AUTO_ROUTE.get("jev")), [])
        self.assertEqual(jev_client.validate_jev(None), [])
        import auto_route
        self.assertEqual(auto_route.validate(AUTO_ROUTE), [])

    def test_bad_blocks(self):
        for bad in (
            "junk", 42, [], {"enabled": "yes"}, {"unknown": 1},
            {"limit_chars": 0}, {"limit_chars": True}, {"timeout_ms": -1},
            {"timeout_ms": 5000}, {"timeout_ms": 301},
            {"min_confidence": 1.5}, {"min_confidence": "high"},
            {"min_confidence": float("nan")}, {"min_confidence": float("inf")},
            {"failure_threshold": 0}, {"cooldown_seconds": -1},
            {"cooldown_seconds": float("inf")},
        ):
            self.assertTrue(jev_client.validate_jev(bad), bad)

    def test_auto_route_rejects_bad_jev_block(self):
        import auto_route
        bad = copy.deepcopy(AUTO_ROUTE)
        bad["jev"] = {"enabled": "yes"}
        self.assertTrue(auto_route.validate(bad))
        bad["jev"] = {"timeout_ms": 0}
        self.assertTrue(auto_route.validate(bad))
        bad["jev"] = {"timeout_ms": 5000}
        self.assertTrue(auto_route.validate(bad))


class AutoRouteIntegrationTests(unittest.TestCase):
    """jev_client wired through AutoRouter.decide_with_sources + the hook."""

    def oc(self, text, tools=None):
        data = {"model": "auto", "messages": [{"role": "user", "content": text}]}
        if tools is not None:
            data["tools"] = tools
        return data

    def test_off_by_default_means_rules_source_and_no_call(self):
        rec = Recorder(body("plan"))
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        import auto_route
        router = auto_route.AutoRouter(jev=client)
        tier, rule, source = router.decide_with_sources(
            self.oc("fix the login bug"), AUTO_ROUTE, "s")
        self.assertEqual((tier, rule), ("executor", "edit_words"))
        self.assertEqual(source, "rules")
        self.assertEqual(rec.calls, [])

    def test_confident_jev_answer_wins_and_keeps_stickiness(self):
        rec = Recorder(body("plan"))
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        import auto_route
        router = auto_route.AutoRouter(jev=client)
        # Rules alone would say executor (edit wording); Jev says plan.
        tier, rule, source = router.decide_with_sources(
            self.oc("fix the login bug"), JEV_ON, "s1")
        self.assertEqual((tier, rule, source), ("planner", "jev", "jev"))
        self.assertEqual(len(rec.calls), 1)
        # The sticky memory now holds planner, so a tool-loop turn keeps it
        # without another Jev call. The appended synthetic continuation is
        # recognised as a loop phrase (same shape as test_auto_route.py).
        loop = {"model": "auto", "messages": [
            {"role": "system", "content": "You are an autonomous coding agent."},
            {"role": "user", "content": "fix the login bug"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "read", "arguments": "{}"}}]},
            {"role": "tool", "content": "file text from the tool"},
            {"role": "user", "content":
             "Summarize the task tool output above and continue with your task."}],
        }
        tier, rule, source = router.decide_with_sources(loop, JEV_ON, "s1")
        self.assertEqual((tier, rule), ("planner", "tool_loop"))
        self.assertEqual(source, "rules")
        self.assertEqual(len(rec.calls), 1)

    def test_junk_jev_falls_back_to_exactly_the_rules(self):
        rec = Recorder(body("plan", 0.1))  # below threshold
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        import auto_route
        router = auto_route.AutoRouter(jev=client)
        data = self.oc("fix the login bug")
        expected = auto_route.classify(data, JEV_ON)
        self.assertEqual(router.decide_with_sources(data, JEV_ON, "s"),
                         (expected[0], expected[1], "rules"))

    def test_plan_mode_survives_confident_jev_answer(self):
        # Explicit signals win: a confident Jev "execute" must not silently
        # leave plan mode. Jev is not even consulted (no network call).
        rec = Recorder(body("execute", 0.99))
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        import auto_route
        router = auto_route.AutoRouter(jev=client)
        pm = {"model": "auto", "messages": [
            {"role": "system", "content": "Plan mode ACTIVE"},
            {"role": "user", "content": "fix the login bug"}]}
        self.assertEqual(router.decide_with_sources(pm, JEV_ON, "pm"), ("planner", "plan_mode", "rules"))
        self.assertEqual(rec.calls, [])

    def test_subagent_and_read_only_outcomes_skip_jev(self):
        rec = Recorder(body("plan", 0.99))
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        import auto_route
        router = auto_route.AutoRouter(jev=client)
        # subagent_edit by header (rules: executor/subagent_edit).
        sub_edit = {"model": "auto", "messages": [
            {"role": "system", "content": "You are an autonomous coding agent. Help the user with their task."},
            {"role": "user", "content": "fix the login timeout bug"}],
            "tools": [{"type": "function", "function": {"name": n}} for n in
                      ("bash", "edit", "glob", "grep", "read", "skill", "task", "todowrite", "webfetch", "write")]}
        self.assertEqual(
            router.decide_with_sources(sub_edit, JEV_ON, "se", {"x-opencode-parent-session-id": "p"}),
            ("executor", "subagent_edit", "rules"))
        # subagent_plan by system text (rules: planner/subagent_plan).
        sub_plan = {"model": "auto", "max_tokens": 1024,
                    "system": ["You are a software architect and planning specialist for Claude Code. You design solutions."],
                    "tools": [{"name": "Read", "input_schema": {}}],
                    "messages": [{"role": "user", "content": "design the caching layer"}]}
        self.assertEqual(router.decide_with_sources(sub_plan, JEV_ON, "sp"), ("planner", "subagent_plan", "rules"))
        # read_only_tools (rules: planner/read_only_tools).
        ro = {"model": "auto", "messages": [
            {"role": "system", "content": "You are an autonomous coding agent. Help the user with their task."},
            {"role": "user", "content": "look into this module"}],
            "tools": [{"name": "Read"}, {"name": "Grep"}]}
        self.assertEqual(router.decide_with_sources(ro, JEV_ON, "ro"), ("planner", "read_only_tools", "rules"))
        self.assertEqual(rec.calls, [])

    def test_background_and_context_turns_skip_jev(self):
        rec = Recorder(body("plan"))
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        import auto_route
        router = auto_route.AutoRouter(jev=client)
        title = {"model": "auto", "messages": [
            {"role": "system", "content": "You are a title generator. You output ONLY a thread title."},
            {"role": "user", "content": "Generate a title for this conversation:\n"},
            {"role": "user", "content": '"Plan how to add a cache"'}]}
        self.assertEqual(router.decide_with_sources(title, JEV_ON, "s")[1], "background")
        big = self.oc("x " * 1700000)
        self.assertEqual(router.decide_with_sources(big, JEV_ON, "s")[1], "context")
        self.assertEqual(rec.calls, [])

    def test_no_real_user_text_skips_jev(self):
        rec = Recorder(body("execute", 0.99))
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        import auto_route
        router = auto_route.AutoRouter(jev=client)
        for data in (
            None, {}, {"messages": []},
            {"messages": [{"role": "user", "content": 42}]},
            {"messages": [{"role": "user", "content": [{"type": "text", "text": 42}]}]},
            {"messages": [{"role": "user", "content": "   "}]},
        ):
            self.assertEqual(router.decide_with_sources(data, JEV_ON, "s"),
                             ("executor", "default", "rules"), data)
        self.assertEqual(rec.calls, [])

    def test_decide_stays_rules_only(self):
        rec = Recorder(body("plan"))
        client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        import auto_route
        router = auto_route.AutoRouter(jev=client)
        self.assertEqual(router.decide(self.oc("fix the login bug"), JEV_ON, "s"),
                         ("executor", "edit_words"))
        self.assertEqual(rec.calls, [])


class HookWiringTests(unittest.TestCase):
    def test_hook_records_auto_source_rules_by_default(self):
        import asyncio
        import opencode_session
        from calls_log import build_record
        routing = {"profile": "test", "offpeak_aliases": [], "peak": {"days": [], "hours": []},
                   "auto_route": AUTO_ROUTE}
        with patch.object(opencode_session, "load_routing", return_value=routing), \
                patch.object(opencode_session, "JevClient") as fake_cls:
            fake_client = fake_cls.return_value
            fake_client.classify.return_value = (None, "rules")
            hook = opencode_session.OpencodeSessionHook()
            self.assertIs(hook._jev_client, fake_client)
            data = {"model": "auto",
                    "messages": [{"role": "user", "content": "fix the login bug"}],
                    "proxy_server_request": {"headers": {"x-opencode-session": "ses_jev"}}}
            import io
            from contextlib import redirect_stdout
            out = io.StringIO()
            with redirect_stdout(out):
                asyncio.run(hook.async_pre_call_hook(None, None, data, "completion"))
            # The fake must actually be consulted (the previous version of
            # this test built the hook before patching, so the real client
            # was used and classify was never called).
            self.assertGreaterEqual(fake_client.classify.call_count, 1)
            self.assertEqual(data["model"], "executor")
            ctx = data["metadata"][opencode_session.CONTEXT_KEY]
            self.assertEqual(ctx["auto_rule"], "edit_words")
            self.assertEqual(ctx["auto_source"], "rules")
            record = build_record({"model_group": "executor"}, ctx, "success")
            self.assertEqual(record["auto_source"], "rules")
            # Rules-decided lines keep the original shape (source is in the log).
            self.assertIn("[auto] auto -> executor (rule: edit_words)", out.getvalue())

    def test_hook_loads_when_jev_import_fails(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "hook_no_jev", ROOT / "opencode_session.py")
        hook = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"jev_client": None}):
            spec.loader.exec_module(hook)
        self.assertIsNone(hook.JevClient)
        self.assertIsInstance(hook.proxy_handler_instance, hook.OpencodeSessionHook)
        self.assertIsNone(hook.proxy_handler_instance._jev_client)

    def test_hook_uses_jev_when_enabled_and_confident(self):
        import asyncio
        import opencode_session
        from calls_log import build_record
        hook = opencode_session.OpencodeSessionHook()
        data = {"model": "auto",
                "messages": [{"role": "user", "content": "fix the login bug"}],
                "proxy_server_request": {"headers": {"x-opencode-session": "ses_jev2"}}}
        routing = {"profile": "test", "offpeak_aliases": [], "peak": {"days": [], "hours": []},
                   "auto_route": JEV_ON}
        rec = Recorder(body("plan"))
        hook._jev_client = jev_client.JevClient(transport=rec, clock=FakeClock(), api_key="k")
        hook._auto_router._jev = hook._jev_client
        with patch.object(opencode_session, "load_routing", return_value=routing):
            import io
            from contextlib import redirect_stdout
            out = io.StringIO()
            with redirect_stdout(out):
                asyncio.run(hook.async_pre_call_hook(None, None, data, "completion"))
        self.assertEqual(data["model"], "planner")
        ctx = data["metadata"][opencode_session.CONTEXT_KEY]
        self.assertEqual((ctx["auto_tier"], ctx["auto_rule"], ctx["auto_source"]),
                         ("planner", "jev", "jev"))
        record = build_record({"model_group": "planner"}, ctx, "success")
        self.assertEqual(record["auto_source"], "jev")
        self.assertIn("source: jev", out.getvalue())
        # Only the redacted summary went out.
        sent = json.dumps(rec.calls[0][1])
        self.assertNotIn("proxy_server_request", sent)
        self.assertNotIn("ses_jev2", sent)


class EventLoopRegressionTests(unittest.TestCase):
    """Review point 4: slow Jev must not block the event loop."""

    def test_slow_jev_does_not_block_other_coroutines(self):
        import asyncio
        import opencode_session

        entered = threading.Event()
        progress = []

        def slow(url, payload, api_key, timeout_seconds):
            entered.set()
            time.sleep(0.25)  # slow enough to block a sync loop, within 300 ms
            return body("plan")

        routing = {"profile": "test", "offpeak_aliases": [], "peak": {"days": [], "hours": []},
                   "auto_route": JEV_ON}
        hook = opencode_session.OpencodeSessionHook()
        hook._jev_client = jev_client.JevClient(
            transport=slow, clock=time.monotonic, api_key="k")
        hook._auto_router._jev = hook._jev_client
        data = {"model": "auto",
                "messages": [{"role": "user", "content": "fix the login bug"}],
                "proxy_server_request": {"headers": {"x-opencode-session": "ses_slow"}}}

        async def ticker():
            # Runs while the hook is in flight: must tick many times.
            for _ in range(12):
                progress.append(1)
                await asyncio.sleep(0.02)

        async def scenario():
            with patch.object(opencode_session, "load_routing", return_value=routing), \
                    patch.dict(os.environ, {"JEV_API_KEY": "k"}, clear=False):
                hook_task = asyncio.create_task(
                    hook.async_pre_call_hook(None, None, data, "completion"))
                tick_task = asyncio.create_task(ticker())
                await asyncio.gather(hook_task, tick_task)
                return hook_task, tick_task

        asyncio.run(scenario())
        self.assertEqual(data["model"], "planner")
        self.assertTrue(entered.is_set())
        # The ticker advanced freely during the slow Jev call (it would be
        # stuck near 0 if the hook blocked the loop synchronously).
        self.assertGreaterEqual(len(progress), 8)


class CallsLogSourceTests(unittest.TestCase):
    def test_auto_source_recorded_only_when_valid(self):
        from calls_log import build_record
        base = {"alias": "auto", "routed": "executor", "auto_tier": "executor", "auto_rule": "jev"}
        rec = build_record({}, {**base, "auto_source": "jev"}, "success")
        self.assertEqual(rec["auto_source"], "jev")
        rec = build_record({}, {**base, "auto_source": "rules"}, "success")
        self.assertEqual(rec["auto_source"], "rules")
        rec = build_record({}, {**base, "auto_source": "bogus"}, "success")
        self.assertNotIn("auto_source", rec)
        rec = build_record({}, base, "success")
        self.assertNotIn("auto_source", rec)


if __name__ == "__main__":
    unittest.main()
