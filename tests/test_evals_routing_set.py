"""Validation tests for evals/routing_set.json (structure and guarantees).

Scoring a router against the set itself is a later task; this file only
enforces the documented guarantees: at least 40 entries, all four tiers
present, required fields on every row, unique ids/texts, both languages
present (including per tier), and the reviewer-pinned tier labels for
key rows. Labels are pinned by id from the reviewer judgement; they are
not derived from any router implementation.
"""
import json
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ROUTING = ROOT / "evals" / "routing_set.json"
TIERS = {"planner", "executor", "fast", "trivial"}
# Reviewer-pinned expected tiers for all 42 rows (r01-r42). A relabel
# in routing_set.json must be a deliberate edit to this dict as well.
PINNED_TIERS = {
    "r01": "planner",
    "r02": "planner",
    "r03": "planner",
    "r04": "planner",
    "r05": "planner",
    "r06": "planner",
    "r07": "planner",
    "r08": "planner",
    "r09": "planner",
    "r10": "planner",
    "r11": "executor",
    "r12": "executor",
    "r13": "executor",
    "r14": "executor",
    "r15": "executor",
    "r16": "executor",
    "r17": "executor",
    "r18": "executor",
    "r19": "executor",
    "r20": "fast",
    "r21": "fast",
    "r22": "fast",
    "r23": "trivial",
    "r24": "fast",
    "r25": "fast",
    "r26": "trivial",
    "r27": "trivial",
    "r28": "trivial",
    "r29": "trivial",
    "r30": "trivial",
    "r31": "trivial",
    "r32": "trivial",
    "r33": "executor",  # fix the typo in the plan document (not planning)
    "r34": "executor",
    "r35": "fast",
    "r36": "trivial",
    "r37": "executor",
    "r38": "fast",
    "r39": "trivial",
    "r40": "executor",
    "r41": "executor",
    "r42": "trivial",
}
# The rows marked hard_negative must be exactly this set: neither an
# all-false file nor a silently added hard-negative row passes.
HARD_NEGATIVE_IDS = {"r33", "r34", "r35", "r36", "r37",
                     "r38", "r39", "r40", "r41", "r42"}
# Minimum (en, pt) counts required per tier. Pins the language split
# per tier so neither language can collapse to a token row.
MIN_PER_TIER_LANG = {
    "planner": (3, 2),
    "executor": (3, 2),
    "fast": (2, 2),
    "trivial": (3, 2),
}


def _load():
    return json.loads(ROUTING.read_text(encoding="utf-8"))


class RoutingSetTests(unittest.TestCase):
    def test_at_least_40_entries(self):
        self.assertGreaterEqual(len(_load()["entries"]), 40)

    def test_tiers_within_the_four(self):
        for e in _load()["entries"]:
            self.assertIn(e["tier"], TIERS, e["id"])

    def test_all_four_tiers_present(self):
        present = {e["tier"] for e in _load()["entries"]}
        self.assertEqual(present, TIERS)

    def test_unique_ids(self):
        ids = [e["id"] for e in _load()["entries"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_unique_texts(self):
        texts = [e["text"] for e in _load()["entries"]]
        self.assertEqual(len(texts), len(set(texts)))

    def test_both_languages_present(self):
        langs = {e["lang"] for e in _load()["entries"]}
        self.assertIn("en", langs)
        self.assertIn("pt", langs)
        self.assertTrue(langs <= {"en", "pt"}, langs)

    def test_entries_well_formed(self):
        for e in _load()["entries"]:
            for field in ("id", "text", "tier", "lang", "hard_negative"):
                self.assertIn(field, e, e.get("id", "?"))
            self.assertTrue(str(e["id"]).strip(), e.get("id", "?"))
            self.assertTrue(str(e["text"]).strip(), e["id"])
            self.assertIn(e["lang"], {"en", "pt"}, e["id"])
            self.assertIsInstance(e["hard_negative"], bool, e["id"])

    def test_pinned_hard_negative_tiers(self):
        by_id = {e["id"]: e for e in _load()["entries"]}
        self.assertEqual(set(PINNED_TIERS), set(by_id))
        for row_id, expected_tier in PINNED_TIERS.items():
            self.assertIn(row_id, by_id)
            self.assertEqual(by_id[row_id]["tier"], expected_tier, row_id)

    def test_hard_negative_ids_exact(self):
        flagged = {e["id"] for e in _load()["entries"] if e["hard_negative"]}
        self.assertEqual(flagged, HARD_NEGATIVE_IDS)

    def test_per_tier_language_minimums(self):
        counts = Counter((e["tier"], e["lang"]) for e in _load()["entries"])
        for tier, (min_en, min_pt) in MIN_PER_TIER_LANG.items():
            self.assertGreaterEqual(counts[(tier, "en")], min_en, f"{tier}/en")
            self.assertGreaterEqual(counts[(tier, "pt")], min_pt, f"{tier}/pt")


if __name__ == "__main__":
    unittest.main()
