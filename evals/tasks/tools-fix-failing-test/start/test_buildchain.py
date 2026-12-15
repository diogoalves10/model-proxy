"""Visible tests for the chain builder. Run with run_tests."""
import unittest

from buildchain import build_chain


class TestBuildChain(unittest.TestCase):
    def test_offpeak_suffix_resolves(self):
        chain = build_chain(
            ["Vendor/Beta-Medium@OFFPEAK", "delta-pro"],
            "Vendor/Beta-Medium@OFFPEAK",
        )
        self.assertEqual(chain, ["Vendor/Beta-Medium@OFFPEAK", "delta-pro"])

    def test_free_models_lead_the_chain(self):
        chain = build_chain(
            ["delta-pro", "alpha-large", "beta-medium"],
            "delta-pro",
        )
        self.assertEqual(chain, ["alpha-large", "beta-medium", "delta-pro"])


if __name__ == "__main__":
    unittest.main()
