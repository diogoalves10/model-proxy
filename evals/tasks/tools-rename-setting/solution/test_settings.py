"""Visible tests for the settings loader (updated behaviour)."""
import unittest

from config_loader import load_settings


class TestSettingsNewBehaviour(unittest.TestCase):
    def test_new_key_used_as_is(self):
        self.assertEqual(load_settings({"timeout_ms": 5000}).timeout_ms, 5000)

    def test_legacy_seconds_converted(self):
        self.assertEqual(load_settings({"request_timeout": 2.5}).timeout_ms, 2500)

    def test_both_new_wins(self):
        cfg = {"request_timeout": 9, "timeout_ms": 1234}
        self.assertEqual(load_settings(cfg).timeout_ms, 1234)

    def test_default(self):
        self.assertEqual(load_settings({}).timeout_ms, 30000)


if __name__ == "__main__":
    unittest.main()
