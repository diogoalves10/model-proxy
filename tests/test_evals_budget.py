"""Unit tests for evalkit.budget (fake runners; no powershell)."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))

from evalkit.budget import (
    BudgetGuard,
    BudgetUnreadable,
    check_budget,
    parse_usage,
    parse_usage_text,
    validate_max_month_percent,
)


def _usage(monthly=10, monthly_status="ok", rolling=5, rolling_status="ok",
           weekly=8, weekly_status="ok"):
    return {
        "usage": {
            "rolling": {"percent": rolling, "status": rolling_status},
            "weekly": {"percent": weekly, "status": weekly_status},
            "monthly": {"percent": monthly, "status": monthly_status},
        }
    }


class ThresholdTests(unittest.TestCase):
    def test_below_threshold_ok(self):
        result = parse_usage(_usage(monthly=69.9))
        self.assertTrue(result.ok)
        self.assertEqual(result.monthly_percent, 69.9)

    def test_equal_threshold_stops(self):
        result = parse_usage(_usage(monthly=70))
        self.assertFalse(result.ok)
        self.assertIn("70", result.reason)
        self.assertEqual(result.monthly_percent, 70.0)

    def test_above_threshold_stops(self):
        result = parse_usage(_usage(monthly=95))
        self.assertFalse(result.ok)

    def test_custom_threshold(self):
        self.assertTrue(parse_usage(_usage(monthly=50), 60).ok)
        self.assertFalse(parse_usage(_usage(monthly=60), 60).ok)

    def test_zero_percent_ok(self):
        result = parse_usage(_usage(monthly=0, rolling=0, weekly=0))
        self.assertTrue(result.ok)


class StatusTests(unittest.TestCase):
    def test_rolling_status_not_ok(self):
        result = parse_usage(_usage(rolling_status="exhausted"))
        self.assertFalse(result.ok)
        self.assertIn("rolling", result.reason)

    def test_weekly_status_not_ok(self):
        result = parse_usage(_usage(weekly_status="error"))
        self.assertFalse(result.ok)
        self.assertIn("weekly", result.reason)

    def test_monthly_status_not_ok(self):
        result = parse_usage(_usage(monthly_status="limited"))
        self.assertFalse(result.ok)
        self.assertIn("monthly", result.reason)

    def test_missing_status_not_ok(self):
        data = _usage()
        del data["usage"]["weekly"]["status"]
        self.assertFalse(parse_usage(data).ok)


class UnreadableTests(unittest.TestCase):
    def test_fake_runner_raises_budget_unreadable(self):
        def runner():
            raise BudgetUnreadable("usage script failed (non-zero exit)")

        result = check_budget(runner=runner)
        self.assertFalse(result.ok)
        self.assertIn("usage unreadable", result.reason)

    def test_fake_runner_timeout(self):
        def runner():
            raise BudgetUnreadable("usage script timed out")

        result = check_budget(runner=runner)
        self.assertFalse(result.ok)
        self.assertIn("timed out", result.reason)

    def test_fake_runner_generic_exception(self):
        def runner():
            raise RuntimeError("boom with secret sk-1234567890 inside")

        result = check_budget(runner=runner)
        self.assertFalse(result.ok)
        self.assertNotIn("sk-1234567890", result.reason)

    def test_invalid_json_text(self):
        result = parse_usage_text("this is not json")
        self.assertFalse(result.ok)
        self.assertIn("not valid JSON", result.reason)

    def test_empty_text(self):
        self.assertFalse(parse_usage_text("").ok)
        self.assertFalse(parse_usage_text("   ").ok)

    def test_non_object_payload(self):
        self.assertFalse(parse_usage([1, 2, 3]).ok)
        self.assertFalse(parse_usage("text").ok)
        self.assertFalse(parse_usage(None).ok)

    def test_missing_usage_field(self):
        result = parse_usage({})
        self.assertFalse(result.ok)
        self.assertIn("usage.usage", result.reason)

    def test_missing_window(self):
        data = _usage()
        del data["usage"]["weekly"]
        result = parse_usage(data)
        self.assertFalse(result.ok)
        self.assertIn("weekly", result.reason)

    def test_missing_percent(self):
        data = _usage()
        del data["usage"]["monthly"]["percent"]
        result = parse_usage(data)
        self.assertFalse(result.ok)
        self.assertIn("percent", result.reason)

    def test_negative_percent(self):
        result = parse_usage(_usage(monthly=-1))
        self.assertFalse(result.ok)
        self.assertIn("percent", result.reason)

    def test_bool_percent_is_not_a_number(self):
        data = _usage()
        data["usage"]["monthly"]["percent"] = True
        self.assertFalse(parse_usage(data).ok)
        data2 = _usage()
        data2["usage"]["rolling"]["percent"] = False
        self.assertFalse(parse_usage(data2).ok)

    def test_string_percent(self):
        data = _usage()
        data["usage"]["monthly"]["percent"] = "12"
        self.assertFalse(parse_usage(data).ok)

    def test_nan_percent_from_json(self):
        # json.loads accepts the non-standard NaN literal by default in
        # Python; the guard must reject it as non-finite.
        text = (
            '{"usage": {"rolling": {"percent": 1, "status": "ok"}, '
            '"weekly": {"percent": 2, "status": "ok"}, '
            '"monthly": {"percent": NaN, "status": "ok"}}}'
        )
        result = parse_usage_text(text)
        self.assertFalse(result.ok)
        self.assertIn("percent", result.reason)

    def test_infinity_percent_from_json(self):
        text = (
            '{"usage": {"rolling": {"percent": 1, "status": "ok"}, '
            '"weekly": {"percent": 2, "status": "ok"}, '
            '"monthly": {"percent": Infinity, "status": "ok"}}}'
        )
        self.assertFalse(parse_usage_text(text).ok)

    def test_reason_never_contains_raw_output(self):
        secret = "sk-supersecret99"
        result = parse_usage_text(f"garbage {secret}")
        self.assertFalse(result.ok)
        self.assertNotIn(secret, result.reason)
        self.assertNotIn("garbage", result.reason)


class CheckBudgetTests(unittest.TestCase):
    def test_runner_returning_dict(self):
        result = check_budget(runner=lambda: _usage(monthly=3))
        self.assertTrue(result.ok)

    def test_runner_returning_text(self):
        result = check_budget(runner=lambda: json.dumps(_usage(monthly=3)))
        self.assertTrue(result.ok)
        result = check_budget(runner=lambda: json.dumps(_usage(monthly=99)))
        self.assertFalse(result.ok)

    def test_guard_class(self):
        guard = BudgetGuard(70, runner=lambda: _usage(monthly=10))
        self.assertTrue(guard.check().ok)
        guard2 = BudgetGuard(runner=lambda: _usage(monthly=80))
        self.assertFalse(guard2.check().ok)
        self.assertEqual(guard2.max_month_percent, 70.0)


class ThresholdValidationTests(unittest.TestCase):
    def test_invalid_values(self):
        for bad in (0, -5, 101, 1000, float("nan"), float("inf"), "70", None, True):
            with self.assertRaises(ValueError, msg=repr(bad)):
                validate_max_month_percent(bad)

    def test_valid_values(self):
        self.assertEqual(validate_max_month_percent(100), 100.0)
        self.assertEqual(validate_max_month_percent(70), 70.0)
        self.assertEqual(validate_max_month_percent(0.5), 0.5)
        self.assertEqual(validate_max_month_percent(99.9), 99.9)

    def test_guard_rejects_invalid_threshold(self):
        with self.assertRaises(ValueError):
            BudgetGuard(0)
        with self.assertRaises(ValueError):
            BudgetGuard(101)


if __name__ == "__main__":
    unittest.main()
