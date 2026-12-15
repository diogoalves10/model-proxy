# Why every correct plan passes the checks

- files_known / files_covered: the prompt lists the exact inventory paths
  and states the goal (new name everywhere, both protocol copies, both
  chat views, both test files change).
- file_order src/protocol/host.ts before src/webview/chatView.ts:
  accepting the new name must precede switching the sender, or the new
  name is rejected between release steps.
- file_order src/host/chatView.ts before README.md: docs describe only
  what works; the handler change must land first.
- No order is forced between the webview protocol copy and the panel
  tests: a tests-first plan that writes the saved-panel restore tests
  before the webview sender switch still satisfies the prompt rule
  "tests for a module are in the same step as the module, or in a
  step before the steps that depend on the module", and coverage is
  enforced only by files_covered and every_step_verified. The earlier
  webview-copy -> panel-tests order wrongly rejected such plans, so
  it was dropped by orchestrator decision.
- not_touched package.json and src/host/panelStore.ts: the manifest
  needs no change, and panelStore reads old names only via the handler
  alias, so it stays untouched. unchanged_files lists exactly these two.
- no_parallel_conflict: two independent steps never touch the same file.

Rubric: the earlier `order-accept-switch-remove` criterion restated
the deterministic file_order host -> sender check (accept before
switch) and repeated the alias facts already covered by the other
criteria, leaving no textual residue worth judging, so it was
dropped by orchestrator decision #12. The permanent-alias rationale
is still judged by `alias-keeps-old-panels` and the sync rationale
by `protocol-copies-in-sync`; each remaining criterion checks plan
text that no deterministic check can verify. Review fix: the rubric
now has a fourth criterion, `saved-panel-writer-uses-new-name`,
which judges the plan's own statement that the host saved-panel
writer writes the new name into saved state (only older saved
panels carry the old name). It overlaps no deterministic check and
no other criterion, bringing the rubric to the brief's 4-5 range;
the dropped `order-accept-switch-remove` stays dropped.

Orchestrator decision (brief deviation): the design brief prescribes
an accept -> switch -> remove order in which the old name is
eventually dropped. This task instead keeps the old name as a
permanent alias for saved panels, by explicit orchestrator
decision #11. The deterministic checks cannot express a remove
phase: a "remove after switch" order would have to make the switch
step depend on every host-touching step, including the later remove
step itself, which is impossible. The alias is therefore kept
permanently by decision, and the prompt Goal states that old saved
panels keep working forever through an alias the receiver accepts.

Two different good plans: (1) accept-both in both protocol copies, then
switch both senders, then restore tests, then docs (the reference);
(2) accept-both, switch webview sender, switch host writer, restore
tests and docs last. Both satisfy every check: the orders above only
constrain sender-after-accept and docs-after-handler. Dropping the old
name is out of scope here: the goal keeps old saved panels working
forever through the alias, so the protocol copies are touched once.
