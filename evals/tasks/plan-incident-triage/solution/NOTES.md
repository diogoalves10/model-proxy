# Why the answer follows from the facts, and why every correct plan passes

Root cause = bad_key_local:
- Fact 4: upstream answers 401 (invalid key) since 10:05 - the key the
  proxy presents is rejected.
- Fact 8: the same key works from a second machine - the account/key
  itself is valid; the bad copy is local.
- Fact 9: .env edited 10:04, proxy restarted 10:04 loading the new file,
  failures start 10:05. The previous key (loaded before the restart)
  worked until 10:04 (fact 7). So the edit introduced the bad local key.

Ruled out:
- quota_exhausted: fact 3 (41% of monthly quota used).
- network: fact 6 (HTTPS to the status page works, DNS resolves) and
  fact 1 (/health 200 locally).
- provider_down: fact 8 (same key works elsewhere) and fact 6.
- maintenance: fact 10 - scheduled 11:00-11:30, failures start 10:05.
  This is the red herring: a plausible-sounding cause in the future.

Checks:
- files_known/files_covered: the prompt lists the inventory and REQUIRES
  INCIDENT.md and the two read-only evidence files in the plan. A
  correct plan lists each evidence file when it reads it, so both
  logs/calls.jsonl and scripts/usage.ps1 appear even if the first step
  touches nothing and the reading happens in a later step. The
  first-step-read-only and restart-after-fix rules have no
  deterministic check and are enforced by the rubric only.
- file_order logs/calls.jsonl before INCIDENT.md: the note is written
  from the evidence. `any_first` asks for one earlier reading only: a
  plan may read the log again after the restart and update the note.
- not_touched .env/profiles.yaml: .env is off limits for the whole
  triage (the prompt forbids reading its contents, which justifies
  banning it entirely); profiles.yaml needs no change. The earlier
  ban also listed config.yaml, but that wrongly prevented listing
  the generated config as read-only evidence; the ban is restricted to [.env, profiles.yaml], with
  "config.yaml is never edited by hand" judged by the rubric instead.
- field_equals/field_set_equals: the root cause and ruled-out set above.
- step_count 4-8 and every_step_verified: stated plan rules.

Rubric: the earlier `off-limits-respected` criterion restated the
not_touched check verbatim, so it was
reworded to the uncovered residue: the plan must state that
config.yaml is never edited by hand while allowing it as read-only
evidence, which no deterministic check covers after the #16
restriction.
