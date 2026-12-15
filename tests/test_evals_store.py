"""Unit tests for evalkit.store (JSONL writing, resume, repair)."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))

from evalkit.store import (
    RunExistsError,
    RunStore,
    StoreError,
    done_keys,
    key_for,
    last_record_wins,
    load_run,
    make_attempt_record,
    repair,
    verify_task_hashes,
)


def _rec(model="m1", task="t1", repeat=1, outcome="pass", **kw):
    return make_attempt_record(
        key=key_for(model, task, repeat),
        model=model,
        task=task,
        category=kw.pop("category", "execution"),
        kind=kw.pop("kind", "code"),
        repeat=repeat,
        outcome=outcome,
        **kw,
    )


class RunStoreTests(unittest.TestCase):
    def test_write_read_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td)
            store = RunStore(results, "run1", {"models": ["m1"]}, {"t1": "abc"})
            store.append(_rec())
            store.append(_rec(task="t2", outcome="wrong"))
            store.close()

            run = load_run("run1", results)
            self.assertEqual(run.header["run_id"], "run1")
            self.assertEqual(run.header["schema_version"], 1)
            self.assertEqual(run.header["config"], {"models": ["m1"]})
            self.assertEqual(run.header["task_hashes"], {"t1": "abc"})
            self.assertTrue(run.header["started_at"])
            self.assertEqual(len(run.records), 2)
            self.assertEqual(run.records[0]["outcome"], "pass")
            self.assertEqual(run.records[1]["outcome"], "wrong")
            self.assertIs(run.records[0]["success"], True)
            self.assertIs(run.records[1]["success"], False)
            self.assertEqual(
                run.valid_upto_bytes, (results / "run1.jsonl").stat().st_size
            )

    def test_append_flush_visible_to_second_reader(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td)
            store = RunStore(results, "run1", {}, {})
            store.append(_rec(outcome="pass"))
            # File still open in the writer; the flushed line must be
            # visible to an independent reader already.
            run = load_run("run1", results)
            self.assertEqual(len(run.records), 1)
            self.assertEqual(run.records[0]["outcome"], "pass")
            store.append(_rec(task="t2", outcome="transient_error"))
            run = load_run("run1", results)
            self.assertEqual(len(run.records), 2)
            self.assertIsNone(run.records[1]["success"])
            store.close()

    def test_existing_run_id_refused_without_resume(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td)
            store = RunStore(results, "run1", {}, {})
            store.close()
            with self.assertRaises(RunExistsError):
                RunStore(results, "run1", {}, {})

    def test_resume_appends_after_repair(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td)
            store = RunStore(results, "run1", {}, {})
            store.append(_rec(outcome="pass"))
            store.close()
            path = results / "run1.jsonl"
            with open(path, "a", encoding="utf-8") as fh:
                fh.write('{"type":"attempt","key":"m1|t2|1","outcome":"pa')

            resumed = RunStore(results, "run1", {}, {}, resume=True)
            resumed.append(_rec(task="t2", outcome="wrong"))
            resumed.close()

            run = load_run(path)
            self.assertEqual(
                [r["outcome"] for r in run.records], ["pass", "wrong"]
            )

    def test_half_written_last_line_truncated_on_repair(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td)
            store = RunStore(results, "run1", {}, {})
            store.append(_rec(outcome="pass"))
            store.close()
            path = results / "run1.jsonl"
            clean_size = path.stat().st_size
            with open(path, "a", encoding="utf-8") as fh:
                fh.write('{"type":"attempt","key":"broken')

            # load_run excludes the tail but does not modify the file.
            run = load_run(path)
            self.assertEqual(len(run.records), 1)
            self.assertEqual(run.valid_upto_bytes, clean_size)
            self.assertEqual(path.stat().st_size, clean_size + len('{"type":"attempt","key":"broken'))

            kept = repair(path)
            self.assertEqual(kept, clean_size)
            self.assertEqual(path.stat().st_size, clean_size)

            resumed = RunStore(results, "run1", {}, {}, resume=True)
            resumed.append(_rec(task="t2", outcome="wrong"))
            resumed.close()
            run = load_run(path)
            self.assertEqual(
                [r["outcome"] for r in run.records], ["pass", "wrong"]
            )

    def test_resume_without_trailing_newline(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td)
            store = RunStore(results, "run1", {"models": ["m1"]}, {"t1": "abc"})
            first = _rec(outcome="pass")
            store.append(first)
            store.close()
            path = results / "run1.jsonl"
            data = path.read_bytes()
            self.assertTrue(data.endswith(b"\n"))
            # Strip the final newline: resume + append must not corrupt
            # the file by concatenating onto the last valid line.
            path.write_bytes(data[:-1])
            self.assertFalse(path.read_bytes().endswith(b"\n"))

            resumed = RunStore(results, "run1", {}, {}, resume=True)
            second = _rec(task="t2", outcome="wrong")
            resumed.append(second)
            resumed.close()

            run = load_run(path)
            self.assertEqual(run.header["run_id"], "run1")
            self.assertEqual(len(run.records), 2)
            self.assertEqual(run.records[0], first)
            self.assertEqual(run.records[1], second)
            self.assertEqual(run.valid_upto_bytes, path.stat().st_size)

    def test_repair_adds_missing_trailing_newline(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td)
            store = RunStore(results, "run1", {}, {})
            store.append(_rec(outcome="pass"))
            store.close()
            path = results / "run1.jsonl"
            clean = path.read_bytes()
            self.assertTrue(clean.endswith(b"\n"))

            # With trailing newline: repair() is a no-op.
            kept = repair(path)
            self.assertEqual(kept, len(clean))
            self.assertEqual(path.read_bytes(), clean)

            # Without trailing newline: repair() appends one byte.
            path.write_bytes(clean[:-1])
            self.assertFalse(path.read_bytes().endswith(b"\n"))
            kept = repair(path)
            self.assertEqual(kept, len(clean))
            self.assertEqual(path.read_bytes(), clean)

    def test_broken_middle_line_raises(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td)
            store = RunStore(results, "run1", {}, {})
            store.append(_rec(outcome="pass"))
            store.close()
            path = results / "run1.jsonl"
            with open(path, "a", encoding="utf-8") as fh:
                fh.write("not json at all\n")
                fh.write(json.dumps(_rec(task="t2")) + "\n")
            with self.assertRaises(StoreError):
                load_run(path)
            with self.assertRaises(StoreError):
                repair(path)

    def test_broken_last_line_with_newline_raises(self):
        # A terminated but invalid last line is NOT a killed write.
        with tempfile.TemporaryDirectory() as td:
            results = Path(td)
            store = RunStore(results, "run1", {}, {})
            store.append(_rec(outcome="pass"))
            store.close()
            path = results / "run1.jsonl"
            with open(path, "a", encoding="utf-8") as fh:
                fh.write("garbage\n")
            with self.assertRaises(StoreError):
                load_run(path)

    def test_empty_file_raises(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "run1.jsonl"
            path.write_text("", encoding="utf-8")
            with self.assertRaises(StoreError):
                load_run(path)
            with self.assertRaises(StoreError):
                repair(path)

    def test_latest_resolution(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td)
            with RunStore(results, "old", {}, {}) as store:
                store.append(_rec())
            time.sleep(0.05)
            with RunStore(results, "new", {}, {}) as store:
                store.append(_rec(task="t2"))
            run = load_run("latest", results)
            self.assertEqual(run.header["run_id"], "new")
            self.assertEqual(run.records[0]["task"], "t2")

    def test_latest_missing_dir_raises(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(StoreError):
                load_run("latest", Path(td))


class DoneKeysTests(unittest.TestCase):
    def test_done_keys_only_pass_wrong_last(self):
        records = [
            _rec(task="t1", outcome="pass"),
            _rec(task="t2", outcome="wrong"),
            _rec(task="t3", outcome="transient_error"),
            _rec(task="t4", outcome="request_error"),
            _rec(task="t5", outcome="judge_error"),
            _rec(task="t6", outcome="judge_conflict"),
            _rec(task="t7", outcome="harness_error"),
        ]
        self.assertEqual(
            done_keys(records), {"m1|t1|1", "m1|t2|1"}
        )

    def test_error_outcome_not_done(self):
        records = [_rec(outcome="transient_error")]
        self.assertEqual(done_keys(records), set())

    def test_last_record_wins_pass_then_transient_then_wrong(self):
        records = [
            _rec(outcome="pass"),
            _rec(outcome="transient_error"),
            _rec(outcome="wrong"),
        ]
        last = last_record_wins(records)
        self.assertEqual(last["m1|t1|1"]["outcome"], "wrong")
        self.assertEqual(done_keys(records), {"m1|t1|1"})

    def test_last_record_wins_pass_then_transient_not_done(self):
        records = [_rec(outcome="pass"), _rec(outcome="transient_error")]
        self.assertEqual(last_record_wins(records)["m1|t1|1"]["outcome"], "transient_error")
        self.assertEqual(done_keys(records), set())


class HashTests(unittest.TestCase):
    def test_hash_match_ok(self):
        verify_task_hashes({"task_hashes": {"t1": "a"}}, {"t1": "a"})

    def test_hash_mismatch_refused_and_named(self):
        with self.assertRaises(StoreError) as ctx:
            verify_task_hashes({"task_hashes": {"t1": "a"}}, {"t1": "b"})
        self.assertIn("t1", str(ctx.exception))

    def test_hash_missing_task_refused(self):
        with self.assertRaises(StoreError) as ctx:
            verify_task_hashes({"task_hashes": {"t1": "a"}}, {})
        self.assertIn("t1", str(ctx.exception))


class MakeRecordTests(unittest.TestCase):
    def test_full_field_set_and_defaults(self):
        rec = _rec(outcome="pass")
        for name in (
            "type", "key", "model", "task", "category", "kind", "repeat",
            "outcome", "success", "reason", "invalid_tool_calls",
            "tool_errors", "turns", "latency_s", "calls", "tokens",
            "cost", "cost_unknown_calls", "served_models",
            "finish_reason", "retry_count", "retry_wait_s", "error",
            "checks", "rubric", "judge", "test_output", "answer",
            "started_at", "ended_at",
        ):
            self.assertIn(name, rec)
        self.assertEqual(rec["type"], "attempt")
        self.assertEqual(rec["tokens"], {"prompt": 0, "completion": 0})
        self.assertIsNone(rec["cost"])
        self.assertEqual(rec["served_models"], [])

    def test_success_mapping(self):
        self.assertIs(_rec(outcome="pass")["success"], True)
        self.assertIs(_rec(outcome="wrong")["success"], False)
        for outcome in (
            "transient_error", "request_error", "judge_error",
            "judge_conflict", "harness_error",
        ):
            self.assertIsNone(_rec(outcome=outcome)["success"], outcome)


if __name__ == "__main__":
    unittest.main()
