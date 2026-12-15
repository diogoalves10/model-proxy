"""Hidden tests for the review tier: one rule per method."""
import copy
import unittest

from builder import FALLBACKS, build_profile
from describe import describe_profile
from profiles_data import PROFILES
from validate import validate_profiles


def with_review(data, chain):
    data = copy.deepcopy(data)
    data["alpha"]["review"] = chain
    return data


class TestValidateReview(unittest.TestCase):
    def test_review_is_known_tier(self):
        data = with_review(PROFILES, ["kimi-pro"])
        self.assertEqual(validate_profiles(data), [])

    def test_missing_review_is_ok(self):
        self.assertEqual(validate_profiles(PROFILES), [])

    def test_unknown_tier_still_error(self):
        data = with_review(PROFILES, ["kimi-pro"])
        data["alpha"]["bogustier"] = ["x"]
        problems = validate_profiles(data)
        self.assertTrue(any("bogustier" in p for p in problems))

    def test_empty_review_chain_is_error(self):
        data = with_review(PROFILES, [])
        self.assertTrue(validate_profiles(data))

    def test_missing_required_tier_still_error(self):
        data = copy.deepcopy(PROFILES)
        del data["beta"]["fast"]
        self.assertTrue(validate_profiles(data))


class TestBuildReview(unittest.TestCase):
    def test_review_key_present(self):
        built = build_profile("alpha")
        self.assertEqual(
            sorted(built["tiers"]),
            ["executor", "fast", "planner", "review", "trivial"],
        )

    def test_review_falls_back_to_planner(self):
        built = build_profile("beta")
        self.assertEqual(built["tiers"]["review"], built["tiers"]["planner"])

    def test_defined_review_used(self):
        data = with_review(PROFILES, ["review-model"])
        built = build_profile("alpha", data)
        self.assertEqual(built["tiers"]["review"], ["review-model"])

    def test_other_tiers_unchanged(self):
        built = build_profile("alpha")
        self.assertEqual(built["tiers"]["planner"], ["kimi-pro", "glm"])
        self.assertEqual(built["tiers"]["executor"], ["step", "minimax"])

    def test_unknown_profile_raises(self):
        with self.assertRaises(ValueError):
            build_profile("nope")


class TestDescribeAndFallbacks(unittest.TestCase):
    def test_describe_includes_review_line(self):
        text = describe_profile("alpha")
        self.assertIn("review: kimi-pro", text)  # planner fallback head

    def test_describe_defined_review(self):
        data = with_review(PROFILES, ["review-model"])
        self.assertIn("review: review-model", describe_profile("alpha", data))

    def test_fallbacks_mapping(self):
        self.assertEqual(FALLBACKS["review"], ["planner"])


if __name__ == "__main__":
    unittest.main()
