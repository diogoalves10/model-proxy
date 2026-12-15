"""Hidden tests for the timeout rename: one method per rule."""
import re
import unittest
from pathlib import Path

import docs_table
from cli import effective_timeout, parse_args
from config_loader import load_settings
from docs_table import SETTINGS_TABLE
from http_client import Client

LEGACY_WORDS = re.compile(r"legacy|\bold(er)?\b|deprecated|former|previous|renamed", re.I)


class TestLoader(unittest.TestCase):
    def test_new_timeout_ms_used_as_is(self):
        self.assertEqual(load_settings({"timeout_ms": 7000}).timeout_ms, 7000)

    def test_legacy_seconds_converted_to_ms(self):
        self.assertEqual(load_settings({"request_timeout": 7}).timeout_ms, 7000)
        self.assertEqual(load_settings({"request_timeout": 2.5}).timeout_ms, 2500)

    def test_legacy_conversion_rounds_half_up(self):
        self.assertEqual(load_settings({"request_timeout": 0.0005}).timeout_ms, 1)
        self.assertEqual(load_settings({"request_timeout": 0.0014}).timeout_ms, 1)
        self.assertEqual(load_settings({"request_timeout": 0.0015}).timeout_ms, 2)

    def test_new_key_wins_when_both_present(self):
        cfg = {"request_timeout": 9, "timeout_ms": 1234}
        self.assertEqual(load_settings(cfg).timeout_ms, 1234)

    def test_default_when_neither_present(self):
        self.assertEqual(load_settings({}).timeout_ms, 30000)

    def test_unrelated_timeout_s_preserved(self):
        s = load_settings({"timeout_s": 12})
        self.assertEqual(s.timeout_s, 12)
        s2 = load_settings({"request_timeout": 3})
        self.assertEqual(s2.timeout_s, 5)

    def test_other_fields_preserved(self):
        s = load_settings({"timeout_ms": 100, "retries": 3, "label": "x"})
        self.assertEqual((s.retries, s.label), (3, "x"))


class TestClient(unittest.TestCase):
    def test_client_timeout_ms_value_and_description(self):
        c = Client(timeout_ms=4500)
        self.assertEqual(c.timeout_ms, 4500)
        self.assertIn("4500", c.describe())

    def test_client_rejects_old_parameter(self):
        with self.assertRaises(TypeError):
            Client(request_timeout=5)


class TestCli(unittest.TestCase):
    def test_cli_accepts_timeout_ms(self):
        self.assertEqual(parse_args(["--timeout-ms", "2500"]).timeout_ms, 2500)

    def test_cli_rejects_old_option(self):
        with self.assertRaises(SystemExit):
            parse_args(["--request-timeout", "5"])

    def test_cli_value_wins_over_config(self):
        s = load_settings({"timeout_ms": 1000})
        self.assertEqual(effective_timeout(2500, s), 2500)
        self.assertEqual(effective_timeout(None, s), 1000)

    def test_cli_rejects_negative_value(self):
        with self.assertRaises(SystemExit):
            parse_args(["--timeout-ms", "-5"])


class TestDocs(unittest.TestCase):
    def test_docs_rules(self):
        names = [row[0] for row in SETTINGS_TABLE]
        self.assertIn("timeout_ms", names)
        row = next(r for r in SETTINGS_TABLE if r[0] == "timeout_ms")
        self.assertIn("milliseconds", row[1].lower())
        # The prompt asks for a mention of the legacy conversion and leaves
        # its place open: the timeout_ms row, a row of its own or a comment.
        source = Path(docs_table.__file__).read_text(encoding="utf-8")
        self.assertTrue(LEGACY_WORDS.search(source) or "request_timeout" in source)
        current = [r for r in SETTINGS_TABLE if r[0] == "request_timeout"]
        # At most a single legacy note row, and it must say so.
        for legacy_row in current:
            self.assertRegex(legacy_row[1], LEGACY_WORDS)


if __name__ == "__main__":
    unittest.main()
