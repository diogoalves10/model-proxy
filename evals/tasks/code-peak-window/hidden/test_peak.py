"""Hidden tests for the peak-window task: one method per rule."""
import unittest
from datetime import datetime, timedelta, timezone

from peak import is_peak

WEEKDAYS = {"days": ["mon", "tue", "wed", "thu", "fri"],
            "hours": [["01:00", "04:00"], ["06:00", "10:00"]]}


def _naive(y, mo, d, h, mi=0, s=0):
    return datetime(y, mo, d, h, mi, s)


# 2024-01-01 is a Monday; 2024-01-05 a Friday; 2024-01-06 Saturday; 2024-01-07 Sunday.
class TestWeekdayWindows(unittest.TestCase):
    def test_normal_window_bounds(self):
        self.assertTrue(is_peak(WEEKDAYS, _naive(2024, 1, 1, 1, 0)))
        self.assertFalse(is_peak(WEEKDAYS, _naive(2024, 1, 1, 4, 0)))
        self.assertTrue(is_peak(WEEKDAYS, _naive(2024, 1, 1, 3, 59, 59)))
        self.assertTrue(is_peak(WEEKDAYS, _naive(2024, 1, 1, 6, 0)))
        self.assertFalse(is_peak(WEEKDAYS, _naive(2024, 1, 1, 10, 0)))
        self.assertFalse(is_peak(WEEKDAYS, _naive(2024, 1, 1, 5, 0)))
        self.assertFalse(is_peak(WEEKDAYS, _naive(2024, 1, 1, 0, 59)))

    def test_weekday_filter(self):
        self.assertFalse(is_peak(WEEKDAYS, _naive(2024, 1, 6, 2, 0)))
        self.assertFalse(is_peak(WEEKDAYS, _naive(2024, 1, 7, 2, 0)))
        self.assertTrue(is_peak(WEEKDAYS, _naive(2024, 1, 5, 9, 59)))
        peak = {"days": ["sun"], "hours": [["01:00", "04:00"]]}
        self.assertTrue(is_peak(peak, _naive(2024, 1, 7, 2, 0)))


class TestTimezoneHandling(unittest.TestCase):
    def test_now_is_read_in_utc(self):
        self.assertTrue(is_peak(WEEKDAYS, _naive(2024, 1, 1, 2, 0)))
        self.assertFalse(is_peak(WEEKDAYS, _naive(2024, 1, 1, 5, 0)))
        aware = datetime(2024, 1, 1, 6, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))
        self.assertTrue(is_peak(WEEKDAYS, aware))
        aware = datetime(2024, 1, 7, 20, 0, tzinfo=timezone(timedelta(hours=-5)))
        self.assertTrue(is_peak(WEEKDAYS, aware))
        aware = datetime(2024, 1, 1, 1, 30, tzinfo=timezone(timedelta(hours=2)))
        self.assertFalse(is_peak(WEEKDAYS, aware))
        aware = datetime(2024, 1, 1, 9, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))
        self.assertFalse(is_peak(WEEKDAYS, aware))
        crossing = {"days": ["fri"], "hours": [["22:00", "02:00"]]}
        aware = datetime(2024, 1, 5, 23, 30, tzinfo=timezone(timedelta(hours=1)))
        self.assertTrue(is_peak(crossing, aware))


class TestMidnightCrossing(unittest.TestCase):
    PEAK = {"days": ["fri"], "hours": [["22:00", "02:00"]]}

    def test_crossing_window_on_start_day(self):
        self.assertTrue(is_peak(self.PEAK, _naive(2024, 1, 5, 22, 0)))
        self.assertTrue(is_peak(self.PEAK, _naive(2024, 1, 5, 23, 0)))
        self.assertTrue(is_peak(self.PEAK, _naive(2024, 1, 5, 23, 59)))
        self.assertFalse(is_peak(self.PEAK, _naive(2024, 1, 5, 21, 59)))

    def test_crossing_window_after_midnight(self):
        self.assertTrue(is_peak(self.PEAK, _naive(2024, 1, 6, 0, 0)))
        self.assertTrue(is_peak(self.PEAK, _naive(2024, 1, 6, 1, 0)))
        self.assertTrue(is_peak(self.PEAK, _naive(2024, 1, 6, 1, 59)))
        self.assertFalse(is_peak(self.PEAK, _naive(2024, 1, 6, 2, 0)))
        self.assertFalse(is_peak(self.PEAK, _naive(2024, 1, 6, 3, 0)))

    def test_crossing_window_belongs_to_start_day(self):
        self.assertFalse(is_peak(self.PEAK, _naive(2024, 1, 7, 1, 0)))
        self.assertFalse(is_peak(self.PEAK, _naive(2024, 1, 6, 23, 0)))
        peak = {"days": ["sat"], "hours": [["22:00", "02:00"]]}
        self.assertTrue(is_peak(peak, _naive(2024, 1, 6, 23, 0)))
        self.assertTrue(is_peak(peak, _naive(2024, 1, 7, 1, 0)))
        self.assertFalse(is_peak(peak, _naive(2024, 1, 7, 2, 0)))

    def test_empty_window_never_matches(self):
        peak = {"days": ["mon"], "hours": [["02:00", "02:00"]]}
        self.assertFalse(is_peak(peak, _naive(2024, 1, 1, 2, 0)))
        self.assertFalse(is_peak(peak, _naive(2024, 1, 1, 0, 0)))
        self.assertFalse(is_peak(peak, _naive(2024, 1, 1, 23, 0)))


class TestMalformedConfig(unittest.TestCase):
    NOW = _naive(2024, 1, 1, 2, 0)  # Monday 02:00, inside the good config

    def test_missing_or_empty_days_or_hours(self):
        self.assertFalse(is_peak({"hours": [["01:00", "04:00"]]}, self.NOW))
        self.assertFalse(is_peak({"days": ["mon"]}, self.NOW))
        self.assertFalse(is_peak({}, self.NOW))
        self.assertFalse(is_peak({"days": [], "hours": [["01:00", "04:00"]]}, self.NOW))
        self.assertFalse(is_peak({"days": ["mon"], "hours": []}, self.NOW))

    def test_wrong_container_types(self):
        self.assertFalse(is_peak({"days": "mon", "hours": [["01:00", "04:00"]]}, self.NOW))
        self.assertFalse(is_peak({"days": 5, "hours": [["01:00", "04:00"]]}, self.NOW))
        self.assertFalse(is_peak({"days": ["mon"], "hours": "01:00-04:00"}, self.NOW))
        self.assertFalse(is_peak(None, self.NOW))
        self.assertFalse(is_peak("peak", self.NOW))

    def test_unknown_days_and_non_string_entries(self):
        self.assertFalse(
            is_peak({"days": ["monday"], "hours": [["01:00", "04:00"]]}, self.NOW))
        self.assertFalse(is_peak({"days": [None], "hours": [["01:00", "04:00"]]}, self.NOW))
        self.assertFalse(is_peak({"days": ["mon"], "hours": [[1, "04:00"]]}, self.NOW))

    def test_bad_time_strings(self):
        for bad in ("1:00", "24:00", "01:60", "ab:cd", "01-00", "0100", "", " 01:00"):
            self.assertFalse(
                is_peak({"days": ["mon"], "hours": [[bad, "04:00"]]}, self.NOW), bad)
            self.assertFalse(
                is_peak({"days": ["mon"], "hours": [["01:00", bad]]}, self.NOW), bad)

    def test_window_must_be_a_pair(self):
        self.assertFalse(is_peak({"days": ["mon"], "hours": [["01:00"]]}, self.NOW))
        self.assertFalse(
            is_peak({"days": ["mon"], "hours": [["01:00", "04:00", "x"]]}, self.NOW))

    def test_now_must_be_a_datetime(self):
        good = {"days": ["mon"], "hours": [["01:00", "04:00"]]}
        self.assertFalse(is_peak(good, "2024-01-01 02:00"))
        self.assertFalse(is_peak(good, 12345))
        self.assertFalse(is_peak(good, datetime(2024, 1, 1).date()))

    def test_malformed_input_never_raises(self):
        weird = [
            (None, None),
            ({}, None),
            ({"days": [[["mon"]]], "hours": [[{"a": 1}, None]]}, self.NOW),
            ({"days": ["mon"], "hours": [[None, None]]}, self.NOW),
        ]
        for peak, now in weird:
            try:
                result = is_peak(peak, now)
            except Exception as exc:  # pragma: no cover - failure path
                self.fail(f"is_peak raised {exc!r} for peak={peak!r}")
            self.assertFalse(result)
        self.assertTrue(is_peak(
            {"days": ["mon"], "hours": [["01:00", "04:00"]]}, self.NOW))


if __name__ == "__main__":
    unittest.main()
