# Why every correct plan passes the checks

- files_known / files_covered: the prompt inventory lists every path.
  A correct plan must cover the resolver, its unit tests, the
  generator, the hook, the endpoint tests and the README.
- file_order model_info.py -> scripts/build_config.py: derived from
  producer facts only, with no order stated in the prompt. The
  generator writes the new alias block into routing.json in the data
  format the resolver module defines, so the generator step needs
  what the resolver step produces (the defined data format). By the
  plan rule "A file may be touched only after the steps that produce
  what it needs", the generator step follows the resolver step. The
  generator only reads the resolver API; it does not need the
  resolver's tests to have run.
- file_order scripts/build_config.py -> opencode_session.py: derived
  from producer facts only, with no order stated in the prompt. The
  hook registers the endpoint against the alias block in routing.json
  which it reads at run time and never writes; routing.json is
  written only by the generator. So the hook step needs what the
  generator step produces (the generated alias block in routing.json).
  By the same plan rule, the hook step follows the generator step.
  A plan that defers running the generator to the endpoint-test step
  still fails this check, correctly: by the producer facts the hook
  registers against a block it does not write, which only the
  generator produces.
- file_order tests/test_alias_endpoint.py -> README.md: the README
  documents only what exists, so it follows the verified endpoint.
  No order is forced between the hook and the endpoint tests (or
  between the endpoint tests and the hook step's own inline checks):
  a tests-first plan that writes the endpoint checks before the
  hook step satisfies the prompt rule "tests for a module are in the
  same step as the module, or in a step before the steps that depend
  on the module", and coverage is enforced only by files_covered and
  every_step_verified. The earlier hook -> endpoint-tests order
  wrongly rejected such plans, so it was dropped on purpose.
- routing.json and config.yaml have no check: a step that runs the
  generator writes them, so a plan may list them there. An earlier
  not_touched check rejected such plans and was dropped.
- unchanged_files: the field_set_equals_any check on task.json accepts
  exactly two sets. (1) [profiles.yaml, calls_log.py]: profiles.yaml
  (already correct) and calls_log.py (unrelated) need no change, and the
  plan's CHANGELOG step touches CHANGELOG.md so it is absent here. (2)
  [profiles.yaml, calls_log.py, CHANGELOG.md]: the same two files, plus
  CHANGELOG.md listed unchanged when the Unreleased line is added
  outside this plan (then the plan has no CHANGELOG step). The reference
  plan.json is variant (1). Any other set fails. The earlier exact-set
  check accepted only variant (1) and wrongly failed variant (2).

Two different good plans: (1) the reference (resolver+unit tests,
generator, hook, endpoint tests, docs); (2) resolver alone, generator,
hook, endpoint tests, a CHANGELOG step for the Unreleased line, then
docs. Both pass every check above.
