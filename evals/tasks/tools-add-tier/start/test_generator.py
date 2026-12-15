"""Visible tests for the config generator (current behaviour)."""
import unittest

from builder import build_profile
from profiles_data import PROFILES
from validate import validate_profiles


class TestGeneratorCurrent(unittest.TestCase):
    def test_profiles_valid(self):
        self.assertEqual(validate_profiles(PROFILES), [])

    def test_build_has_four_tiers(self):
        built = build_profile("alpha")
        self.assertEqual(sorted(built["tiers"]), ["executor", "fast", "planner", "trivial"])


if __name__ == "__main__":
    unittest.main()
