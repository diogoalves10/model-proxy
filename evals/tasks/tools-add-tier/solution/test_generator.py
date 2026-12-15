"""Visible tests for the config generator (updated behaviour)."""
import unittest

from builder import build_profile
from profiles_data import PROFILES
from validate import validate_profiles


class TestGeneratorUpdated(unittest.TestCase):
    def test_profiles_valid(self):
        self.assertEqual(validate_profiles(PROFILES), [])

    def test_build_has_review_tier(self):
        built = build_profile("alpha")
        self.assertEqual(
            sorted(built["tiers"]),
            ["executor", "fast", "planner", "review", "trivial"],
        )
        # alpha defines no review: falls back to planner.
        self.assertEqual(built["tiers"]["review"], built["tiers"]["planner"])


if __name__ == "__main__":
    unittest.main()
