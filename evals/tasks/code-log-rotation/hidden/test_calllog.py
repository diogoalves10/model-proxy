"""Hidden tests for the rotating call-log task: one rule per method.

Budgets are derived from the measured on-disk size of one record line,
so the tests behave the same on every platform (text-mode newline
translation differs between Windows and POSIX).
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from calllog import CallLogger, build_record, short_error


def _lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def _line_size(record):
    """On-disk size of one appended record, measured with a probe log."""
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "probe.jsonl"
        CallLogger(p, 10**9).append(record)
        return p.stat().st_size


class TestRotationBasics(unittest.TestCase):
    def test_two_arg_constructor_default_one_backup(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "calls.jsonl"
            size = _line_size({"n": 1})
            log = CallLogger(p, size + 1)  # every append after the first rotates
            log.append({"n": 1})
            log.append({"n": 2})
            log.append({"n": 3})
            self.assertTrue((Path(td) / "calls.jsonl.1").exists())
            self.assertFalse((Path(td) / "calls.jsonl.2").exists())
            self.assertEqual(_lines(p)[-1], {"n": 3})
            self.assertEqual(_lines(Path(td) / "calls.jsonl.1"), [{"n": 2}])

    def test_backup_zero_truncates(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "calls.jsonl"
            size = _line_size({"n": 1})
            log = CallLogger(p, size + 1, backups=0)
            log.append({"n": 1})
            log.append({"n": 2})
            log.append({"n": 3})
            self.assertFalse((Path(td) / "calls.jsonl.1").exists())
            self.assertEqual(_lines(p), [{"n": 3}])

    def test_exact_fit_does_not_rotate(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "calls.jsonl"
            size = _line_size({"n": 1})
            log = CallLogger(p, size * 2)  # two lines fit exactly
            log.append({"n": 1})
            log.append({"n": 2})
            self.assertFalse((Path(td) / "calls.jsonl.1").exists())
            self.assertEqual(_lines(p), [{"n": 1}, {"n": 2}])

    def test_rotates_before_exceeding_write(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "calls.jsonl"
            size = _line_size({"n": 1})
            log = CallLogger(p, size + 1)  # a second line cannot fit
            log.append({"n": 1})
            log.append({"n": 2})  # triggers the rotation
            self.assertEqual(_lines(p), [{"n": 2}])
            self.assertEqual(_lines(Path(td) / "calls.jsonl.1"), [{"n": 1}])


class TestBackupChain(unittest.TestCase):
    def test_numbered_backups_newest_first(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "calls.jsonl"
            size = _line_size({"n": 1})
            log = CallLogger(p, size + 1, backups=3)
            for i in range(1, 8):
                log.append({"n": i})
            self.assertEqual(_lines(p), [{"n": 7}])
            self.assertEqual(_lines(Path(td) / "calls.jsonl.1"), [{"n": 6}])
            self.assertEqual(_lines(Path(td) / "calls.jsonl.2"), [{"n": 5}])
            self.assertEqual(_lines(Path(td) / "calls.jsonl.3"), [{"n": 4}])
            self.assertFalse((Path(td) / "calls.jsonl.4").exists())

    def test_oldest_backup_discarded(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "calls.jsonl"
            size = _line_size({"n": 1})
            log = CallLogger(p, size + 1, backups=2)
            for i in range(1, 6):
                log.append({"n": i})
            self.assertEqual(_lines(Path(td) / "calls.jsonl.2"), [{"n": 3}])
            self.assertFalse((Path(td) / "calls.jsonl.3").exists())

    def test_gap_in_chain_rotates_cleanly(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "calls.jsonl"
            probe = Path(td) / "probe.jsonl"
            CallLogger(probe, 10**9).append({"n": 2})
            size = probe.stat().st_size
            log = CallLogger(p, size + 1, backups=3)
            log.append({"n": 1})
            log.append({"n": 2})
            self.assertEqual(_lines(p), [{"n": 2}])
            self.assertEqual(_lines(Path(td) / "calls.jsonl.1"), [{"n": 1}])
            self.assertFalse((Path(td) / "calls.jsonl.2").exists())


class TestOversizedLines(unittest.TestCase):
    def test_oversized_line_on_missing_file(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "calls.jsonl"
            log = CallLogger(p, 10)
            log.append({"data": "x" * 50})
            self.assertEqual(_lines(p), [{"data": "x" * 50}])
            self.assertFalse((Path(td) / "calls.jsonl.1").exists())

    def test_oversized_line_on_empty_file(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "calls.jsonl"
            p.write_bytes(b"")
            log = CallLogger(p, 10)
            log.append({"data": "x" * 50})
            self.assertEqual(_lines(p), [{"data": "x" * 50}])
            self.assertFalse((Path(td) / "calls.jsonl.1").exists())

    def test_oversized_line_rotates_nonempty_file(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "calls.jsonl"
            p.write_text('{"n": 1}\n', encoding="utf-8")
            log = CallLogger(p, 10)
            log.append({"data": "x" * 50})
            self.assertEqual(_lines(p), [{"data": "x" * 50}])
            self.assertEqual(_lines(Path(td) / "calls.jsonl.1"), [{"n": 1}])


class TestFailureAndBytes(unittest.TestCase):
    def test_failing_replace_keeps_record(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "calls.jsonl"
            size = _line_size({"n": 1})
            log = CallLogger(p, size + 1, backups=2)
            log.append({"n": 1})
            # The first os.replace of the rotation (oldest-backup unlink
            # is not a replace; with one record there is no .1 to shift,
            # so the failing replace is the final log -> .1 rename) is
            # forced to fail. Rotating stops at once; the chain may be
            # left partly shifted and no rollback is promised. Only the
            # record must survive and the call must not raise.
            with mock.patch("calllog.os.replace", side_effect=OSError("boom")):
                log.append({"n": 2})  # must not raise
            self.assertIn({"n": 2}, _lines(p))

    def test_utf8_bytes_counted_for_rotation(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "calls.jsonl"
            # 20 e-acute characters: 2 JSON bytes each. The line is 30
            # characters long but 50 UTF-8 bytes long (plus 1-2 extra
            # bytes for the platform newline on disk). The budget 90 is
            # strictly between the character total for two lines
            # (2 * 30 = 60 chars, at most 64 on disk) and the byte total
            # (2 * 50 = 100 bytes), so a char-counting logger does NOT
            # rotate on the second append while a byte-counting one
            # MUST, on every platform with no branch on os.name.
            record = {"v": "\u00e9" * 20}
            self.assertEqual(len(json.dumps(record, ensure_ascii=False) + "\n"), 30)
            self.assertEqual(len((json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")), 50)
            log = CallLogger(p, 90, backups=1)
            log.append(record)
            log.append(record)  # must rotate: 50+50 bytes (plus CRLF) > 90
            self.assertTrue((Path(td) / "calls.jsonl.1").exists())
            self.assertEqual(_lines(p), [record])
            self.assertEqual(_lines(Path(td) / "calls.jsonl.1"), [record])

    def test_build_record_preserved(self):
        rec = build_record(
            {"model": "m", "response_time": 1.5, "startTime": 0, "endTime": 1},
            {"session": "s", "alias": "a", "routed": "a@offpeak"},
            "success",
        )
        self.assertEqual(rec["session"], "s")
        self.assertEqual(rec["latency_ms"], 1500)
        self.assertTrue(rec["offpeak"])
        self.assertEqual(short_error("  a\n b  "), "a b")


if __name__ == "__main__":
    unittest.main()
