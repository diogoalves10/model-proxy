"""Unit tests for evalkit.summary (percentiles + table). Pure, no I/O."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))

from evalkit.store import key_for, make_attempt_record
from evalkit.summary import (
    build_rows,
    format_cost,
    percentile_nearest_rank,
    render_table,
)


def _rec(model="m1", task="t1", repeat=1, outcome="pass", category="execution",
         kind="code", **kw):
    return make_attempt_record(
        key=key_for(model, task, repeat),
        model=model,
        task=task,
        category=category,
        kind=kind,
        repeat=repeat,
        outcome=outcome,
        **kw,
    )


class PercentileTests(unittest.TestCase):
    def test_empty(self):
        self.assertIsNone(percentile_nearest_rank([], 50))
        self.assertIsNone(percentile_nearest_rank([], 95))

    def test_single_value(self):
        self.assertEqual(percentile_nearest_rank([7.0], 50), 7.0)
        self.assertEqual(percentile_nearest_rank([7.0], 95), 7.0)

    def test_nearest_rank_n4(self):
        values = [40.0, 10.0, 30.0, 20.0]  # unsorted on purpose
        self.assertEqual(percentile_nearest_rank(values, 50), 20.0)  # rank 2
        self.assertEqual(percentile_nearest_rank(values, 95), 40.0)  # rank 4
        self.assertEqual(percentile_nearest_rank(values, 100), 40.0)
        self.assertEqual(percentile_nearest_rank(values, 1), 10.0)

    def test_nearest_rank_n20(self):
        values = [float(i) for i in range(1, 21)]  # 1..20
        self.assertEqual(percentile_nearest_rank(values, 50), 10.0)  # rank 10
        self.assertEqual(percentile_nearest_rank(values, 95), 19.0)  # rank 19

    def test_edges(self):
        values = [1.0, 2.0, 3.0]
        self.assertEqual(percentile_nearest_rank(values, 0), 1.0)
        self.assertEqual(percentile_nearest_rank(values, 100), 3.0)


class FormatCostTests(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(format_cost(1.234, False), "1.234")

    def test_unknown_suffix(self):
        self.assertEqual(format_cost(1.234, True), "1.234+?")

    def test_no_data(self):
        self.assertEqual(format_cost(None, False), "-")
        self.assertEqual(format_cost(None, True), "-")

    def test_zero_known(self):
        self.assertEqual(format_cost(0.0, False), "0.000")
        self.assertEqual(format_cost(0.0, True), "0.000+?")

    def test_non_finite_is_dash(self):
        self.assertEqual(format_cost(float("nan"), False), "-")
        self.assertEqual(format_cost(float("nan"), True), "-")
        self.assertEqual(format_cost(float("inf"), False), "-")
        self.assertEqual(format_cost(float("-inf"), True), "-")


class BuildRowsTests(unittest.TestCase):
    def test_success_rate_uses_pass_over_graded(self):
        records = [
            _rec(task="t1", outcome="pass", latency_s=1.0, cost=0.1,
                 tokens_prompt=10, tokens_completion=5),
            _rec(task="t2", outcome="wrong", latency_s=3.0, cost=0.2,
                 tokens_prompt=20, tokens_completion=7),
            _rec(task="t3", outcome="transient_error", latency_s=99.0,
                 cost=None, tokens_prompt=1, tokens_completion=1),
            _rec(task="t4", outcome="request_error", cost=None),
            _rec(task="t5", outcome="judge_error", cost=None),
            _rec(task="t6", outcome="judge_conflict", cost=None),
            _rec(task="t7", outcome="harness_error", cost=None),
        ]
        rows = {(r.model, r.category): r for r in build_rows(records)}
        row = rows[("m1", "execution")]
        self.assertEqual(row.passes, 1)
        self.assertEqual(row.graded, 2)
        self.assertEqual(row.transient, 1)
        self.assertEqual(row.other_errors, 4)
        # Latency percentiles over graded only: transient 99s excluded.
        self.assertEqual(row.p50, 1.0)
        self.assertEqual(row.p95, 3.0)
        # Tokens over all attempts.
        self.assertEqual(row.tokens_in, 31)
        self.assertEqual(row.tokens_out, 13)
        # Cost: known sum with unknown marker (transient had no cost).
        self.assertAlmostEqual(row.cost_known_sum, 0.3)
        self.assertTrue(row.cost_unknown)
        total = rows[("m1", "all")]
        self.assertEqual(total.graded, 2)

    def test_dash_cases(self):
        records = [_rec(outcome="transient_error", cost=None)]
        text = render_table(records)
        self.assertIn("0/0", text)
        # success/p50/p95 have no data -> "-"
        lines = text.splitlines()
        row_line = next(l for l in lines if l.startswith("m1"))
        cells = row_line.split()
        self.assertIn("-", cells)
        # cost: no records with known cost -> "-"
        self.assertTrue(row_line.rstrip().endswith("-"))

    def test_cost_plain_when_all_known(self):
        records = [
            _rec(task="t1", outcome="pass", cost=0.5),
            _rec(task="t2", outcome="wrong", cost=0.25),
        ]
        text = render_table(records)
        self.assertIn("0.750", text)
        self.assertNotIn("+?", text)

    def test_cost_zero_known_stays_zero(self):
        records = [_rec(outcome="pass", cost=0.0)]
        text = render_table(records)
        self.assertIn("0.000", text)
        self.assertNotIn("+?", text)

    def test_cost_unknown_suffix_in_table(self):
        records = [
            _rec(task="t1", outcome="pass", cost=0.5),
            _rec(task="t2", outcome="wrong", cost=None),
        ]
        text = render_table(records)
        self.assertIn("0.500+?", text)

    def test_last_record_wins_dedupe(self):
        records = [
            _rec(outcome="transient_error", cost=None, tokens_prompt=999),
            _rec(outcome="pass", cost=0.5, tokens_prompt=10),
        ]
        rows = build_rows(records)
        row = next(r for r in rows if r.category == "execution")
        self.assertEqual(row.passes, 1)
        self.assertEqual(row.graded, 1)
        self.assertEqual(row.transient, 0)  # superseded record ignored
        self.assertEqual(row.tokens_in, 10)
        self.assertFalse(row.cost_unknown)

    def test_rows_sorted_model_category_total(self):
        records = [
            _rec(model="m2", task="p1", category="planning", kind="plan", outcome="pass"),
            _rec(model="m1", task="c1", category="execution", outcome="pass"),
            _rec(model="m1", task="p2", category="planning", kind="plan", outcome="wrong"),
        ]
        keys = [(r.model, r.category) for r in build_rows(records)]
        self.assertEqual(
            keys,
            [("m1", "execution"), ("m1", "planning"), ("m1", "all"),
             ("m2", "planning"), ("m2", "all")],
        )


class MalformedRecordTests(unittest.TestCase):
    """A resumed record with malformed numeric fields must not crash
    the summary: bad values count as 0/unknown."""

    def _bad_record(self, **overrides):
        record = {
            "model": "m1", "task": "t1", "category": "execution",
            "kind": "code", "outcome": "pass", "key": "m1|t1|0",
            "latency_s": 1.0, "cost": 0.5,
            "invalid_tool_calls": 0,
            "tokens": {"prompt": 0, "completion": 0},
        }
        record.update(overrides)
        return record

    def test_malformed_numeric_fields_do_not_crash(self):
        records = [
            self._bad_record(
                invalid_tool_calls="x",
                tokens={"prompt": "x", "completion": "y"},
                cost="bad",
            ),
        ]
        rows = build_rows(records)
        row = next(r for r in rows if r.category == "execution")
        self.assertEqual(row.passes, 1)
        self.assertEqual(row.invalid_tool_calls, 0)
        self.assertEqual(row.tokens_in, 0)
        self.assertEqual(row.tokens_out, 0)
        self.assertIsNone(row.cost_known_sum)
        self.assertTrue(row.cost_unknown)
        text = render_table(records)
        self.assertIn("m1", text)

    def test_mixed_malformed_and_valid_records(self):
        # One bad record must not stop the good record's values from
        # being summed, and the malformed cost marks the total unknown.
        records = [
            self._bad_record(task="t1", key="m1|t1|0",
                             tokens={"prompt": "oops"}, cost="bad",
                             invalid_tool_calls="oops"),
            self._bad_record(task="t2", key="m1|t2|0", cost=0.25,
                             tokens={"prompt": 10, "completion": 5},
                             invalid_tool_calls=2),
        ]
        text = render_table(records)
        self.assertIn("0.250+?", text)
        self.assertIn("10", text)

    def test_non_finite_latency_and_cost_are_unknown(self):
        # JSON accepts NaN/Infinity, so a resumed record can carry
        # them: latency is dropped (no graded latency) and cost
        # counts as unknown instead of rendering nan/inf columns.
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(bad=bad):
                records = [self._bad_record(latency_s=bad, cost=bad)]
                rows = build_rows(records)
                row = next(r for r in rows if r.category == "execution")
                self.assertEqual(row.latencies, [])
                self.assertIsNone(row.p50)
                self.assertIsNone(row.cost_known_sum)
                self.assertTrue(row.cost_unknown)
                text = render_table(records)
                self.assertNotIn("nan", text)
                self.assertNotIn("inf", text)

    def test_non_finite_judge_cost_is_unknown(self):
        judge = {
            "model": "judge-x", "calls": 1,
            "tokens": {"prompt": 1, "completion": 1},
            "cost": float("nan"), "cost_unknown": False,
        }
        records = [
            self._bad_record(judge=judge, cost=0.1),
        ]
        text = render_table(records, judge_name="judge-x")
        self.assertNotIn("nan", text)
        self.assertIn("cost -", text)

    def test_malformed_judge_fields_do_not_crash(self):
        judge = {
            "model": "judge-x", "calls": "oops",
            "tokens": {"prompt": "oops", "completion": "oops"},
            "cost": "bad", "cost_unknown": False,
        }
        records = [
            self._bad_record(judge=judge, cost=0.1,
                             tokens={"prompt": 1, "completion": 1}),
        ]
        text = render_table(records, judge_name="judge-x")
        self.assertIn("judge judge-x:", text)
        self.assertNotIn("oops", text)


class RenderTableTests(unittest.TestCase):
    def test_table_contains_rows_and_matrix(self):
        records = [
            _rec(model="m1", task="task-a", outcome="pass", latency_s=1.0,
                 cost=0.1),
            _rec(model="m1", task="task-b", outcome="wrong", latency_s=2.0,
                 cost=0.1),
            _rec(model="m2", task="task-a", outcome="pass", latency_s=1.5,
                 cost=0.2),
            _rec(model="m2", task="task-b", outcome="pass", latency_s=2.5,
                 cost=0.2),
        ]
        text = render_table(records)
        self.assertIn("model", text)
        self.assertIn("category", text)
        self.assertIn("pass/graded", text)
        self.assertIn("m1", text)
        self.assertIn("m2", text)
        self.assertIn("execution", text)
        self.assertIn("all", text)
        # Matrix section.
        self.assertIn("passes/graded by task:", text)
        self.assertIn("task-a", text)
        self.assertIn("task-b", text)
        self.assertIn("1/1", text)
        self.assertIn("0/1", text)
        # ASCII only.
        text.encode("ascii")

    def test_zero_records(self):
        text = render_table([])
        self.assertIn("(no data)", text)
        self.assertIn("model", text)
        self.assertEqual(len(text.splitlines()), 2)

    def test_checks_only_note_when_rubric_all_null(self):
        records = [
            _rec(task="p1", category="planning", kind="plan",
                 outcome="pass", rubric=None),
            _rec(task="p2", category="planning", kind="plan",
                 outcome="wrong", rubric=None),
        ]
        text = render_table(records)
        self.assertIn("checks only", text)

    def test_no_checks_only_note_when_rubric_present(self):
        records = [
            _rec(task="p1", category="planning", kind="plan",
                 outcome="pass", rubric=0.9),
            _rec(task="p2", category="planning", kind="plan",
                 outcome="wrong", rubric=None),
        ]
        text = render_table(records)
        self.assertNotIn("checks only", text)

    def test_plus_question_from_cost_unknown_calls_in_record(self):
        # The record cost is known, but another call in the same
        # record had no cost: "+?" must still appear.
        records = [_rec(outcome="pass", cost=0.5, cost_unknown_calls=2)]
        text = render_table(records)
        self.assertIn("0.500+?", text)

    def test_judge_line_summed_from_records(self):
        judge = {
            "model": "judge-x", "calls": 2,
            "tokens": {"prompt": 300, "completion": 120},
            "cost": 0.004, "cost_unknown": False,
        }
        records = [
            _rec(task="p1", category="planning", kind="plan",
                 outcome="pass", rubric=1.0, judge=judge, cost=0.1),
        ]
        text = render_table(records, judge_name="judge-x")
        self.assertIn("judge judge-x: 2 calls, tokens 300/120, cost 0.004", text)
        self.assertNotIn("checks only", text)

    def test_checks_only_line_hidden_when_judge_configured(self):
        records = [
            _rec(task="p1", category="planning", kind="plan",
                 outcome="pass", rubric=None),
        ]
        text = render_table(records, judge_name="judge-x")
        self.assertNotIn("checks only", text)
        self.assertIn("judge judge-x:", text)


if __name__ == "__main__":
    unittest.main()
