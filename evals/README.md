# Evals

Offline-first evaluation harness for choosing models and routing tiers
for this proxy. Standard library only, no network in dry-run mode.

## What is here

- `tasks/` - 15 self-contained tasks as data files (12 to 16 required):
  - execution (11): 8 `code` (fix/apply/write a function, graded by hidden
    tests in a sandbox) and 3 `tools` (multi-file edits through file
    tools; each declares a protected file that must stay untouched: two
    generated files and one reference-data file). Hidden suites use one
    test method per rule group (12 to 14 methods per task), so a failure
    names the sub-rule checked; the log-rotation and add-tier tasks keep
    one filesystem scenario per method.
  - planning (4): graded by deterministic checks plus a rubric scored
    by a judge model. The judge must not be one of the models under
    test in the same comparison; its raw answer is kept in the run file.
- `routing_set.json` - a labelled set of 42 short English/Portuguese
  requests with the expected tier (`planner`, `executor`, `fast`,
  `trivial`), including hard negatives, to score a router offline without
  spending quota. Labels are independent of any router implementation.
  Tier convention in this set: `trivial` covers titles, brief
  summaries, classification and commit messages; `fast` covers search
  and simple tasks, including a longer document summary that requires
  comprehension.
- `run.py` - the runner (see below).
- `evalkit/` - the harness: task loading, sandbox, graders, canned
  (dry-run) client, budget guard, resumable JSONL store, summary.

## Running

Dry-run (no network, canned answers; canned-right must score 100% and
canned-wrong 0% on every task):

```
.venv\Scripts\python.exe evals\run.py --dry-run
```

Real run through the local proxy (the key comes from
`LITELLM_MASTER_KEY`; `scripts\run-evals.ps1` loads `.env` for its own
process and forwards all arguments):

```
.\scripts\run-evals.ps1 --models executor,planner --tasks execution --repeats 3 --concurrency 1
```

Options: `--models`, `--judge`, `--tasks` (ids, `execution`, `planning`
or `all`), `--repeats`, `--concurrency` (default 1), `--batch-size`,
`--retries`, `--timeout`, `--sandbox-timeout`, `--max-tokens`,
`--temperature`, `--max-month-percent` (default 70; the run stops before
the limit, checked before each batch, and stops if usage cannot be
read), `--base-url`, `--resume`, `--list`.

Each run writes one JSONL file under `evals/results/` (git-ignored) and
prints a summary table (success rate, p50/p95 latency, tokens, cost).
A stopped run can be resumed with `--resume <run-id|latest>`. Transient
errors (429, 5xx, timeout) are retried with backoff and reported
separately from wrong answers. Model-written code is graded in a
temporary folder, in a subprocess with a timeout and an environment
without any key. That is isolation against accidents only, not a
security boundary: the graded code runs as the same user with full
filesystem access and unrestricted network, so it can read or write
paths outside the temporary folder. Only the harness's own writes are
confined to the temporary workspace; do not rely on confinement that
is not there.
