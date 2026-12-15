"""Full dry-run and runner behaviour tests (slice 5).

These drive ``evalkit.runner.main()`` with injected seams in a temp
results dir, against the real example tasks in evals/tasks. No network.
"""
import io
import json
import shutil
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evals"))

from evalkit import runner, store, tasks  # noqa: E402
from evalkit.canned import CannedClient  # noqa: E402
from evalkit.client import ChatResponse  # noqa: E402

TASKS_ROOT = ROOT / "evals" / "tasks"


def _run_main(argv, **kwargs):
    kwargs.setdefault("results_dir", None)
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = runner.main(argv, **kwargs)
    return code, buf.getvalue()


class DryRunTests(unittest.TestCase):
    def test_full_dry_run_exit_and_records(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "results"
            code, out = _run_main(
                ["--dry-run", "--run-id", "dry-test"],
                results_dir=results, tasks_root=TASKS_ROOT,
            )
            self.assertEqual(code, 0, out)
            path = results / "dry-test.jsonl"
            self.assertTrue(path.is_file())
            lines = path.read_text(encoding="utf-8").splitlines()
            header = json.loads(lines[0])
            self.assertEqual(header["type"], "run")
            records = [json.loads(x) for x in lines[1:]]
            n_tasks = len(tasks.load_tasks(TASKS_ROOT))
            self.assertEqual(len(records), 3 * n_tasks)  # 3 canned models x tasks
            by_key = {r["key"]: r for r in records}
            for key, record in by_key.items():
                model = key.split("|")[0]
                if model in ("canned-right", "canned-flaky"):
                    self.assertEqual(record["outcome"], "pass", key)
                    self.assertTrue(record["success"], key)
                else:
                    self.assertEqual(record["outcome"], "wrong", key)
                    self.assertFalse(record["success"], key)
            # Judge engaged for the reference plan only.
            plan_right = by_key["canned-right|plan-alias-endpoint|0"]
            self.assertIsNotNone(plan_right["judge"])
            self.assertEqual(plan_right["rubric"], 1.0)
            plan_wrong = by_key["canned-wrong|plan-alias-endpoint|0"]
            self.assertIsNone(plan_wrong["judge"])
            self.assertFalse(all(c["ok"] for c in plan_wrong["checks"]))
            # Flaky retried once.
            self.assertEqual(by_key["canned-flaky|code-peak-window|0"]["retry_count"], 1)

    def test_judge_not_called_for_failing_plan(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "results"
            created = {}

            def factory(config):
                client = CannedClient(
                    {s.id: s for s in tasks.load_tasks(TASKS_ROOT)}
                )
                created["client"] = client
                return client

            code, out = _run_main(
                ["--dry-run", "--models", "canned-wrong", "--run-id", "dry-wrong"],
                results_dir=results, tasks_root=TASKS_ROOT, client_factory=factory,
            )
            self.assertEqual(code, 0, out)  # wrong passing nothing is expected
            # Calls per kind: code 1, plan 1 (judge NOT called), tools 2
            # (list_files + final text).
            counts = {"code": 0, "plan": 0, "tools": 0}
            for spec in tasks.load_tasks(TASKS_ROOT):
                counts[spec.kind] += 1
            expected = counts["code"] * 1 + counts["plan"] * 1 + counts["tools"] * 2
            self.assertEqual(created["client"].calls, expected)

    def test_list_exit_zero(self):
        with tempfile.TemporaryDirectory() as td:
            code, out = _run_main(
                ["--list"], results_dir=Path(td) / "r", tasks_root=TASKS_ROOT
            )
            self.assertEqual(code, 0)
            self.assertIn("code-peak-window", out)
            self.assertIn("plan-alias-endpoint", out)
            self.assertIn("tools-fix-failing-test", out)

    def test_real_model_name_in_dry_run_refused(self):
        with tempfile.TemporaryDirectory() as td:
            code, _out = _run_main(
                ["--dry-run", "--models", "gpt-real-model"],
                results_dir=Path(td) / "r", tasks_root=TASKS_ROOT,
            )
            self.assertEqual(code, 2)

    def test_unknown_task_id_exit2(self):
        with tempfile.TemporaryDirectory() as td:
            code, _out = _run_main(
                ["--dry-run", "--tasks", "no-such-task"],
                results_dir=Path(td) / "r", tasks_root=TASKS_ROOT,
            )
            self.assertEqual(code, 2)

    def test_invalid_max_month_percent_exit2(self):
        with tempfile.TemporaryDirectory() as td:
            code, _out = _run_main(
                ["--dry-run", "--max-month-percent", "0"],
                results_dir=Path(td) / "r", tasks_root=TASKS_ROOT,
            )
            self.assertEqual(code, 2)


class ResumeTests(unittest.TestCase):
    def _seed_run(self, results: Path, run_id="dry-seed"):
        code, _ = _run_main(
            ["--dry-run", "--run-id", run_id],
            results_dir=results, tasks_root=TASKS_ROOT,
        )
        self.assertEqual(code, 0)
        return results / f"{run_id}.jsonl"

    def test_resume_latest_reruns_only_unfinished(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "results"
            path = self._seed_run(results)
            # Craft a transient_error as the LAST record for one key:
            # everything else is pass/wrong (done), this one must re-run.
            target_key = "canned-right|code-peak-window|0"
            made_up = store.make_attempt_record(
                key=target_key, model="canned-right",
                task="code-peak-window", category="execution", kind="code",
                repeat=0, outcome="transient_error", error="simulated",
                started_at=store.now_iso(), ended_at=store.now_iso(),
            )
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(made_up) + "\n")
            before = len(path.read_text(encoding="utf-8").splitlines())
            code, out = _run_main(
                ["--resume", "latest", "--dry-run"],
                results_dir=results, tasks_root=TASKS_ROOT,
            )
            self.assertEqual(code, 0, out)
            after = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(after), before + 1)  # only the re-run key appended
            last = json.loads(after[-1])
            self.assertEqual(last["key"], target_key)
            self.assertEqual(last["outcome"], "pass")

    def test_changed_task_hash_refused_on_resume(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            copied = base / "tasks"
            shutil.copytree(TASKS_ROOT, copied)
            results = base / "results"
            code, _ = _run_main(
                ["--dry-run", "--run-id", "dry-hash"],
                results_dir=results, tasks_root=copied,
            )
            self.assertEqual(code, 0)
            victim = copied / "code-peak-window" / "start" / "peak.py"
            victim.write_text(
                victim.read_text(encoding="utf-8") + "\n# tampered\n",
                encoding="utf-8",
            )
            code, _ = _run_main(
                ["--resume", "dry-hash", "--dry-run"],
                results_dir=results, tasks_root=copied,
            )
            self.assertEqual(code, 2)

    def test_existing_run_id_without_resume_exit2(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "r"
            kwargs = dict(results_dir=results, tasks_root=TASKS_ROOT)
            code1, _ = _run_main(["--dry-run", "--run-id", "dup"], **kwargs)
            self.assertEqual(code1, 0)
            code2, _ = _run_main(["--dry-run", "--run-id", "dup"], **kwargs)
            self.assertEqual(code2, 2)


class BudgetAndAuthTests(unittest.TestCase):
    def test_budget_stop_exit3_no_attempts(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "r"

            def stop_guard():
                return SimpleNamespace(ok=False, reason="monthly usage 99% >= limit 70%")

            code, out = _run_main(
                ["--dry-run", "--run-id", "dry-budget"],
                results_dir=results, tasks_root=TASKS_ROOT, budget_check=stop_guard,
            )
            self.assertEqual(code, 3, out)
            self.assertIn("Resume with:", out)
            lines = (results / "dry-budget.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)  # header only: no attempt ran

    def test_auth_error_aborts_exit2(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "r"
            from evalkit.client import AuthError

            class AuthClient:
                def complete(self, messages, model, **_kw):
                    raise AuthError("HTTP 401: bad key")

            code, out = _run_main(
                ["--models", "some-model", "--run-id", "real-auth"],
                results_dir=results, tasks_root=TASKS_ROOT,
                client_factory=lambda cfg: AuthClient(),
                budget_check=lambda: SimpleNamespace(ok=True, reason="ok"),
            )
            self.assertEqual(code, 2, out)
            self.assertIn("Authentication failed", out)


class JudgeConflictTests(unittest.TestCase):
    def test_served_model_conflict_voids_verdict(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "r"
            specs = {s.id: s for s in tasks.load_tasks(TASKS_ROOT)}

            class ConflictClient:
                """Everything served by 'shared-model'; judge valid all-met."""

                def complete(self, messages, model, tools=None, session_id=""):
                    if model == "canned-judge":
                        rubric_ids = [r["id"] for r in specs["plan-alias-endpoint"].rubric]
                        content = json.dumps({
                            "scores": [
                                {"id": rid, "met": True, "evidence": "ok"}
                                for rid in rubric_ids
                            ]
                        })
                        return ChatResponse(
                            content=content, tool_calls=[], prompt_tokens=1,
                            completion_tokens=1, latency_s=0.0, cost=None,
                            cost_unknown=True, served_model="openai/shared-model",
                            finish_reason="stop", retry_count=0, retry_wait_s=0.0,
                        )
                    # model under test: reference plan, served by the same model
                    plan = (specs["plan-alias-endpoint"].folder / "solution" / "plan.json").read_text(encoding="utf-8")
                    return ChatResponse(
                        content=plan, tool_calls=[], prompt_tokens=1,
                        completion_tokens=1, latency_s=0.0, cost=None,
                        cost_unknown=True, served_model="openai/shared-model",
                        finish_reason="stop", retry_count=0, retry_wait_s=0.0,
                    )

            code, out = _run_main(
                ["--models", "canned-right", "--judge", "canned-judge",
                 "--tasks", "plan-alias-endpoint", "--run-id", "conflict"],
                results_dir=results, tasks_root=TASKS_ROOT,
                client_factory=lambda cfg: ConflictClient(),
                budget_check=lambda: SimpleNamespace(ok=True, reason="ok"),
            )
            self.assertEqual(code, 0, out)  # real-mode run finishes
            lines = (results / "conflict.jsonl").read_text(encoding="utf-8").splitlines()
            records = [json.loads(x) for x in lines[1:]]
            self.assertEqual(records[0]["outcome"], "judge_conflict")
            self.assertIsNone(records[0]["success"])
            self.assertIsNotNone(records[0]["judge"])


class ResumeConflictTests(unittest.TestCase):
    def _seed(self, results):
        code, _ = _run_main(
            ["--dry-run", "--run-id", "dry-seed-rc"],
            results_dir=results, tasks_root=TASKS_ROOT,
        )
        self.assertEqual(code, 0)

    def test_resume_with_models_refused_exit2(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "r"
            self._seed(results)
            code, _ = _run_main(
                ["--resume", "dry-seed-rc", "--dry-run", "--models", "canned-right"],
                results_dir=results, tasks_root=TASKS_ROOT,
            )
            self.assertEqual(code, 2)

    def test_resume_with_run_id_refused_exit2(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "r"
            self._seed(results)
            code, _ = _run_main(
                ["--resume", "dry-seed-rc", "--dry-run", "--run-id", "other"],
                results_dir=results, tasks_root=TASKS_ROOT,
            )
            self.assertEqual(code, 2)

    def test_resume_latest_dry_only_sees_dry_runs(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "r"
            results.mkdir(parents=True)
            # A real run newer than the dry run must not be picked by
            # "--resume latest --dry-run".
            self._seed(results)
            real = store.RunStore(
                results, "realnewer",
                {"models": [], "dry_run": False}, {}, resume=False,
            )
            real.close()
            code, out = _run_main(
                ["--resume", "latest", "--dry-run"],
                results_dir=results, tasks_root=TASKS_ROOT,
            )
            self.assertEqual(code, 0, out)
            self.assertEqual((results / "dry-seed-rc.jsonl").stat().st_size > 0, True)

    def test_resume_real_run_with_dry_run_flag_refused(self):
        # Review point 1: --resume <real> --dry-run must exit 2, never
        # silently run for real (or silently become a canned run).
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "r"
            results.mkdir(parents=True)
            real = store.RunStore(
                results, "realrun",
                {"models": ["some-model"], "dry_run": False}, {}, resume=False,
            )
            real.close()
            called = []

            def factory(cfg):
                called.append(cfg)
                raise AssertionError("client must not be built")

            code, _out = _run_main(
                ["--resume", "realrun", "--dry-run"],
                results_dir=results, tasks_root=TASKS_ROOT,
                client_factory=factory,
            )
            self.assertEqual(code, 2)
            self.assertEqual(called, [])

    def test_resume_latest_matches_by_header_not_filename(self):
        # Review point 2: a custom dry run-id has no "dry-" prefix;
        # '--resume latest' without --dry-run must refuse it (it is a
        # dry run by header), and with --dry-run must pick it.
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "r"
            code, _ = _run_main(
                ["--dry-run", "--run-id", "reviewer-dry1"],
                results_dir=results, tasks_root=TASKS_ROOT,
            )
            self.assertEqual(code, 0)
            code, _out = _run_main(
                ["--resume", "latest"],
                results_dir=results, tasks_root=TASKS_ROOT,
                client_factory=lambda cfg: (_ for _ in ()).throw(
                    AssertionError("real client must not run")),
            )
            self.assertEqual(code, 2)
            code, out = _run_main(
                ["--resume", "latest", "--dry-run"],
                results_dir=results, tasks_root=TASKS_ROOT,
            )
            self.assertEqual(code, 0, out)

    def test_bad_run_id_exit2(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "r"
            for bad in (".hidden", "with space", "a" * 81):
                with self.subTest(bad=bad):
                    code, _ = _run_main(
                        ["--dry-run", "--run-id", bad],
                        results_dir=results, tasks_root=TASKS_ROOT,
                    )
                    self.assertEqual(code, 2)


class ParallelWorkerErrorTests(unittest.TestCase):
    def test_worker_exception_becomes_harness_error_record(self):
        # Review point 16: a BaseException escaping _execute_attempt in
        # a worker must synthesize a harness_error record, not propagate.
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "r"

            class BoomClient:
                def complete(self, messages, model, tools=None, session_id=""):
                    raise RuntimeError("worker exploded")

            code, out = _run_main(
                ["--models", "model-a", "--tasks", "code-peak-window",
                 "--concurrency", "2", "--run-id", "workerboom"],
                results_dir=results, tasks_root=TASKS_ROOT,
                client_factory=lambda cfg: BoomClient(),
                budget_check=lambda: SimpleNamespace(ok=True, reason="ok"),
            )
            self.assertEqual(code, 0, out)
            lines = (results / "workerboom.jsonl").read_text(encoding="utf-8").splitlines()
            records = [json.loads(x) for x in lines[1:]]
            self.assertTrue(records)
            self.assertEqual(records[0]["outcome"], "harness_error")


class JudgeCorrectionTests(unittest.TestCase):
    def test_after_the_fact_conflict_appends_corrected_record(self):
        # The plan attempt is judged cleanly first; a LATER attempt
        # falls back to the judge's model. At the end of the loop the
        # verdict is void: a corrected judge_conflict record (judge
        # kept, success null) is appended.
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "r"
            specs = {s.id: s for s in tasks.load_tasks(TASKS_ROOT)}

            class LateFallbackClient:
                def complete(self, messages, model, tools=None, session_id=""):
                    if model == "canned-judge":
                        rubric_ids = [r["id"] for r in specs["plan-alias-endpoint"].rubric]
                        content = json.dumps({
                            "scores": [
                                {"id": rid, "met": True, "evidence": "ok"}
                                for rid in rubric_ids
                            ]
                        })
                        return ChatResponse(
                            content=content, tool_calls=[], prompt_tokens=1,
                            completion_tokens=1, latency_s=0.0, cost=None,
                            cost_unknown=True, served_model="prov/judge-model",
                            finish_reason="stop", retry_count=0, retry_wait_s=0.0,
                        )
                    if model == "model-a":
                        plan = (specs["plan-alias-endpoint"].folder / "solution" / "plan.json").read_text(encoding="utf-8")
                        return ChatResponse(
                            content=plan, tool_calls=[], prompt_tokens=1,
                            completion_tokens=1, latency_s=0.0, cost=None,
                            cost_unknown=True, served_model="prov/model-a-served",
                            finish_reason="stop", retry_count=0, retry_wait_s=0.0,
                        )
                    # model-b falls back to the judge's model.
                    code = (specs["code-peak-window"].folder / "solution" / "peak.py").read_text(encoding="utf-8")
                    return ChatResponse(
                        content=f"```python\n{code}\n```", tool_calls=[], prompt_tokens=1,
                        completion_tokens=1, latency_s=0.0, cost=None,
                        cost_unknown=True, served_model="prov/judge-model",
                        finish_reason="stop", retry_count=0, retry_wait_s=0.0,
                    )

            code, out = _run_main(
                ["--models", "model-a,model-b", "--judge", "canned-judge",
                 "--run-id", "lateconflict"],
                results_dir=results, tasks_root=TASKS_ROOT,
                client_factory=lambda cfg: LateFallbackClient(),
                budget_check=lambda: SimpleNamespace(ok=True, reason="ok"),
            )
            self.assertEqual(code, 0, out)
            lines = (results / "lateconflict.jsonl").read_text(encoding="utf-8").splitlines()
            records = [json.loads(x) for x in lines[1:]]
            plan_records = [r for r in records if r["task"] == "plan-alias-endpoint"]
            # Two plan attempts (model-a, model-b) plus the one
            # corrected record appended at the end of the loop.
            self.assertEqual(len(plan_records), 3)
            # No double correction: exactly one judge_conflict record.
            self.assertEqual(
                [r["outcome"] for r in plan_records].count("judge_conflict"), 1
            )
            corrected = plan_records[-1]
            self.assertEqual(corrected["outcome"], "judge_conflict")
            self.assertIsNone(corrected["success"])
            self.assertIsNotNone(corrected["judge"])
            self.assertIsNone(corrected["rubric"])


    def test_budget_stop_still_appends_judge_correction(self):
        # Regression (task E1 problem 4): a budget stop after batch
        # 16 must still void judge-scored passes whose judge served
        # model is among the tested served models, and keep exit 3.
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "r"
            specs = {s.id: s for s in tasks.load_tasks(TASKS_ROOT)}

            class BudgetLateFallbackClient:
                def complete(self, messages, model, tools=None, session_id=""):
                    if model == "canned-judge":
                        rubric_ids = [r["id"] for r in specs["plan-alias-endpoint"].rubric]
                        content = json.dumps({
                            "scores": [
                                {"id": rid, "met": True, "evidence": "ok"}
                                for rid in rubric_ids
                            ]
                        })
                        return ChatResponse(
                            content=content, tool_calls=[], prompt_tokens=1,
                            completion_tokens=1, latency_s=0.0, cost=None,
                            cost_unknown=True, served_model="prov/judge-model",
                            finish_reason="stop", retry_count=0, retry_wait_s=0.0,
                        )
                    if model == "model-a":
                        plan = (specs["plan-alias-endpoint"].folder / "solution" / "plan.json").read_text(encoding="utf-8")
                        return ChatResponse(
                            content=plan, tool_calls=[], prompt_tokens=1,
                            completion_tokens=1, latency_s=0.0, cost=None,
                            cost_unknown=True, served_model="prov/model-a-served",
                            finish_reason="stop", retry_count=0, retry_wait_s=0.0,
                        )
                    code = (specs["code-peak-window"].folder / "solution" / "peak.py").read_text(encoding="utf-8")
                    return ChatResponse(
                        content=f"```python\n{code}\n```", tool_calls=[], prompt_tokens=1,
                        completion_tokens=1, latency_s=0.0, cost=None,
                        cost_unknown=True, served_model="prov/judge-model",
                        finish_reason="stop", retry_count=0, retry_wait_s=0.0,
                    )

            guard_state = {"calls": 0}

            def budget_guard():
                guard_state["calls"] += 1
                if guard_state["calls"] >= 2:
                    return SimpleNamespace(
                        ok=False, reason="monthly usage 99% >= limit 70%")
                return SimpleNamespace(ok=True, reason="ok")

            # Sequential workers=1 with batch size 16: batch 1 has
            # 3 models x 3 tasks = 9 attempts (includes the judged
            # plan pass + the later judge-model fallback), batch 2
            # is stopped by the guard before it runs.
            code, out = _run_main(
                ["--models", "model-a,model-b,model-c", "--judge", "canned-judge",
                 "--batch-size", "16", "--concurrency", "1",
                 "--run-id", "budgetconflict"],
                results_dir=results, tasks_root=TASKS_ROOT,
                client_factory=lambda cfg: BudgetLateFallbackClient(),
                budget_check=budget_guard,
            )
            self.assertEqual(code, 3, out)
            self.assertEqual(guard_state["calls"], 2)
            lines = (results / "budgetconflict.jsonl").read_text(encoding="utf-8").splitlines()
            records = [json.loads(x) for x in lines[1:]]
            plan_records = [r for r in records if r["task"] == "plan-alias-endpoint"]
            model_a_plans = [r for r in plan_records if r["model"] == "model-a"]
            self.assertGreaterEqual(len(model_a_plans), 2)
            self.assertEqual(model_a_plans[0]["outcome"], "pass")
            corrected = model_a_plans[-1]
            self.assertEqual(corrected["outcome"], "judge_conflict")
            self.assertIsNone(corrected["success"])
            self.assertIsNotNone(corrected["judge"])
            self.assertIsNone(corrected["rubric"])
            self.assertEqual(
                [r["outcome"] for r in plan_records].count("judge_conflict"), 1
            )


class RedactionTests(unittest.TestCase):
    def test_runner_redact_removes_literal_key(self):
        # A harness-side error echoing the literal master key (not
        # sk-prefixed) must not reach stdout/stderr via the runner.
        import os
        from unittest import mock

        secret = "literal-master-secret-98765"
        with mock.patch.dict(os.environ, {"LITELLM_MASTER_KEY": secret}):
            out = runner._redact(f"failed with key {secret} in message")
        self.assertNotIn(secret, out)
        self.assertIn("***", out)

    def test_harness_error_record_redacts_literal_key(self):
        with tempfile.TemporaryDirectory() as td:
            import os
            from unittest import mock

            secret = "literal-master-secret-13579"

            class EchoClient:
                def complete(self, messages, model, **_kw):
                    raise RuntimeError(f"echoed key {secret}")

            with mock.patch.dict(os.environ, {"LITELLM_MASTER_KEY": secret}):
                code, out = _run_main(
                    ["--models", "model-a", "--tasks", "code-peak-window",
                     "--run-id", "redact-test"],
                    results_dir=Path(td) / "r", tasks_root=TASKS_ROOT,
                    client_factory=lambda cfg: EchoClient(),
                    budget_check=lambda: SimpleNamespace(ok=True, reason="ok"),
                )
            self.assertEqual(code, 0)
            self.assertNotIn(secret, out)
            lines = (Path(td) / "r" / "redact-test.jsonl").read_text(encoding="utf-8").splitlines()
            record = json.loads(lines[1])
            self.assertEqual(record["outcome"], "harness_error")
            self.assertNotIn(secret, json.dumps(record))


class RetryCounterTests(unittest.TestCase):
    def test_failed_call_retries_are_added_not_maxed(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "r"
            specs = {s.id: s for s in tasks.load_tasks(TASKS_ROOT)}
            from evalkit.client import TransientError

            class TwoTurnClient:
                """First turn ok (retry 2), second turn fails (retry 3)."""

                def __init__(self):
                    self.n = 0

                def complete(self, messages, model, tools=None, session_id=""):
                    self.n += 1
                    if self.n == 1:
                        return ChatResponse(
                            content="", tool_calls=[{
                                "id": "c1", "name": "list_files", "arguments": "{}",
                            }], prompt_tokens=1, completion_tokens=1,
                            latency_s=0.0, cost=None, cost_unknown=True,
                            served_model="prov/x", finish_reason="tool_calls",
                            retry_count=2, retry_wait_s=1.5,
                        )
                    raise TransientError("boom", retry_count=3, retry_wait_s=2.5)

            code, out = _run_main(
                ["--models", "model-a", "--tasks", "tools-fix-failing-test",
                 "--run-id", "retryadd"],
                results_dir=results, tasks_root=TASKS_ROOT,
                client_factory=lambda cfg: TwoTurnClient(),
                budget_check=lambda: SimpleNamespace(ok=True, reason="ok"),
            )
            self.assertEqual(code, 0, out)
            lines = (results / "retryadd.jsonl").read_text(encoding="utf-8").splitlines()
            record = json.loads(lines[1])
            self.assertEqual(record["outcome"], "transient_error")
            self.assertEqual(record["retry_count"], 5)
            self.assertEqual(record["retry_wait_s"], 4.0)


class ProgressAndResumeCommandTests(unittest.TestCase):
    def _record(self, **overrides):
        rec = store.make_attempt_record(
            key="k", model="m", task="t", category="execution",
            kind="code", repeat=0, outcome="pass",
        )
        rec.update(overrides)
        return rec

    def test_print_progress_null_timestamps(self):
        # store.make_attempt_record defaults started_at/ended_at to
        # None; printing progress for such a record must not crash.
        buf = io.StringIO()
        with redirect_stdout(buf):
            runner._print_progress(self._record())
        out = buf.getvalue()
        self.assertIn("m t repeat 0: pass (-)", out)
        self.assertTrue(out.rstrip().endswith("-"))

    def test_print_progress_missing_timestamps(self):
        record = self._record()
        del record["started_at"]
        del record["ended_at"]
        buf = io.StringIO()
        with redirect_stdout(buf):
            runner._print_progress(record)
        self.assertIn("m t repeat 0: pass (-)", buf.getvalue())

    def test_print_progress_one_null_timestamp(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            runner._print_progress(
                self._record(started_at=store.now_iso(), ended_at=None)
            )
        self.assertTrue(buf.getvalue().rstrip().endswith("-"))

    def test_print_progress_valid_timestamps(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            runner._print_progress(
                self._record(
                    started_at="2026-01-01T00:00:00+00:00",
                    ended_at="2026-01-01T00:00:01.500000+00:00",
                )
            )
        self.assertIn("1.5s", buf.getvalue())

    def test_print_progress_invalid_timestamp_string(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            runner._print_progress(
                self._record(started_at="not-a-time", ended_at="also-not")
            )
        self.assertTrue(buf.getvalue().rstrip().endswith("-"))

    def test_resume_command_includes_dry_run(self):
        self.assertEqual(
            runner._resume_command("dry-123", True),
            "python evals/run.py --dry-run --resume dry-123",
        )
        self.assertEqual(
            runner._resume_command("real-123", False),
            "python evals/run.py --resume real-123",
        )


class ConcurrencyAbortTests(unittest.TestCase):
    def _script_client(self, behaviour):
        plan_text = (TASKS_ROOT / "plan-alias-endpoint" / "solution" / "plan.json").read_text(encoding="utf-8")
        code = (TASKS_ROOT / "code-peak-window" / "solution" / "peak.py").read_text(encoding="utf-8")

        class ScriptClient:
            def __init__(self):
                self.lock = threading.Lock()
                self.n = 0

            def complete(self, messages, model, tools=None, session_id=""):
                with self.lock:
                    self.n += 1
                    n = self.n
                if behaviour == "auth" and n == 2:
                    from evalkit.client import AuthError

                    raise AuthError("HTTP 401: bad key")
                if behaviour == "interrupt" and n == 2:
                    raise KeyboardInterrupt
                if model == "canned-judge":
                    specs = {s.id: s for s in tasks.load_tasks(TASKS_ROOT)}
                    rubric_ids = [r["id"] for r in specs["plan-alias-endpoint"].rubric]
                    content = json.dumps({
                        "scores": [
                            {"id": rid, "met": True, "evidence": "ok"}
                            for rid in rubric_ids
                        ]
                    })
                    return ChatResponse(
                        content=content, tool_calls=[], prompt_tokens=1,
                        completion_tokens=1, latency_s=0.0, cost=None,
                        cost_unknown=True, served_model="prov/judge",
                        finish_reason="stop", retry_count=0, retry_wait_s=0.0,
                    )
                if model == "model-ok":
                    return ChatResponse(
                        content=f"```python\n{code}\n```", tool_calls=[],
                        prompt_tokens=1, completion_tokens=1, latency_s=0.0,
                        cost=None, cost_unknown=True,
                        served_model="prov/model-ok-served",
                        finish_reason="stop", retry_count=0, retry_wait_s=0.0,
                    )
                return ChatResponse(
                    content=plan_text, tool_calls=[], prompt_tokens=1,
                    completion_tokens=1, latency_s=0.0, cost=None,
                    cost_unknown=True, served_model="prov/model-plan-served",
                    finish_reason="stop", retry_count=0, retry_wait_s=0.0,
                )

        return ScriptClient

    def test_auth_abort_keeps_finished_records_exit2(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "r"
            factory_client = self._script_client("auth")
            code, out = _run_main(
                ["--models", "model-ok,model-plan", "--judge", "canned-judge",
                 "--concurrency", "3", "--run-id", "conc-auth"],
                results_dir=results, tasks_root=TASKS_ROOT,
                client_factory=lambda cfg: factory_client(),
                budget_check=lambda: SimpleNamespace(ok=True, reason="ok"),
            )
            self.assertEqual(code, 2, out)
            lines = (results / "conc-auth.jsonl").read_text(encoding="utf-8").splitlines()
            records = [json.loads(x) for x in lines[1:]]
            # At least one attempt finished before the abort and its
            # record is on disk (finished results are not lost).
            self.assertGreaterEqual(len(records), 1)
            self.assertTrue(any(r["outcome"] in ("pass", "wrong") for r in records))

    def test_keyboard_interrupt_keeps_finished_records_exit130(self):
        with tempfile.TemporaryDirectory() as td:
            results = Path(td) / "r"
            factory_client = self._script_client("interrupt")
            code, out = _run_main(
                ["--models", "model-ok,model-plan", "--judge", "canned-judge",
                 "--concurrency", "3", "--run-id", "conc-int"],
                results_dir=results, tasks_root=TASKS_ROOT,
                client_factory=lambda cfg: factory_client(),
                budget_check=lambda: SimpleNamespace(ok=True, reason="ok"),
            )
            self.assertEqual(code, 130, out)
            lines = (results / "conc-int.jsonl").read_text(encoding="utf-8").splitlines()
            records = [json.loads(x) for x in lines[1:]]
            self.assertGreaterEqual(len(records), 1)
            self.assertTrue(any(r["outcome"] in ("pass", "wrong") for r in records))


if __name__ == "__main__":
    unittest.main()
