"""Visible tests for the settings loader (old behaviour)."""
import unittest

from config_loader import load_settings


class TestSettingsOldBehaviour(unittest.TestCase):
    def test_seconds_stored(self):
        self.assertEqual(load_settings({"request_timeout": 2.5}).request_timeout, 2.5)

    def test_default_seconds(self):
        self.assertEqual(load_settings({}).request_timeout, 30)


if __name__ == "__main__":
    unittest.main()
