"""Timestamp formatting checks for the log-format helper."""
import unittest

from logfmt import format_timestamp


class TestFormatTimestamp(unittest.TestCase):
    def test_epoch_zero(self):
        self.assertEqual(format_timestamp(0), "1970-01-01T00:00:00.000+00:00")

    def test_milliseconds_preserved(self):
        self.assertEqual(format_timestamp(1.5), "1970-01-01T00:00:01.500+00:00")
        self.assertEqual(format_timestamp(1.25), "1970-01-01T00:00:01.250+00:00")

    def test_submillisecond_truncated(self):
        self.assertEqual(format_timestamp(1.234567), "1970-01-01T00:00:01.234+00:00")

    def test_invalid_input_returns_none(self):
        self.assertIsNone(format_timestamp(None))
        self.assertIsNone(format_timestamp("not-a-number"))


if __name__ == "__main__":
    unittest.main()
