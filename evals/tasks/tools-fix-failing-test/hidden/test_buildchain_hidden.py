"""Hidden tests for the canonical-name task."""
import unittest

from buildchain import build_chain
from catalog import lookup_profile
from names import canonical_model_name


class TestCanonicalName(unittest.TestCase):
    def test_strips_one_provider_prefix_only(self):
        # Only the part before the FIRST "/" is a provider prefix;
        # "a/b/c" keeps "b/c" whole.
        self.assertEqual(canonical_model_name("vendor/alpha-large"), "alpha-large")
        self.assertEqual(canonical_model_name("a/b/c"), "b/c")

    def test_strips_offpeak_suffix_before_case(self):
        self.assertEqual(canonical_model_name("Vendor/Alpha-Large@offpeak"), "alpha-large")
        self.assertEqual(canonical_model_name("ALPHA-LARGE@OFFPEAK"), "alpha-large")
        self.assertEqual(canonical_model_name("Vendor/Beta-Medium@OFFPEAK"), "beta-medium")

    def test_lowercases_rest(self):
        self.assertEqual(canonical_model_name("OpenAI/GPT-Alpha"), "gpt-alpha")


class TestLookupProfile(unittest.TestCase):
    def test_two_slash_name_looks_up_only_through_catalogue(self):
        # "x/y/alpha-large" canonicalises to "y/alpha-large", which is
        # not a catalog key: the profile is None. A catalogue that
        # keyed on the last part only would wrongly find alpha-large.
        self.assertIsNone(lookup_profile("x/y/alpha-large"))

    def test_offpeak_suffix_resolves(self):
        profile = lookup_profile("vendor/Alpha-Large@offpeak")
        self.assertIsNotNone(profile)
        self.assertEqual(profile["tier"], "free")

    def test_unknown_name_is_none(self):
        self.assertIsNone(lookup_profile("no-such-model"))


class TestBuildChainHidden(unittest.TestCase):
    def test_offpeak_requested_model_resolves(self):
        chain = build_chain(
            ["vendor/alpha-large@offpeak", "delta-pro"],
            "vendor/alpha-large@offpeak",
        )
        self.assertEqual(chain, ["vendor/alpha-large@offpeak", "delta-pro"])

    def test_unknown_model_raises_value_error(self):
        with self.assertRaises(ValueError):
            build_chain(["no-such-model", "delta-pro"], "no-such-model")

    def test_free_before_paid_ordering(self):
        chain = build_chain(
            ["delta-pro", "alpha-large", "gamma-small"],
            "delta-pro",
        )
        self.assertEqual(chain, ["alpha-large", "delta-pro", "gamma-small"])


if __name__ == "__main__":
    unittest.main()
