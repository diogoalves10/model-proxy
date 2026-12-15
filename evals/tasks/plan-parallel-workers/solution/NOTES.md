# Why every correct plan passes the checks

- Producer facts in the prompt force the file orders: validate.py reads
  the data in profiles_data.py; builder.py consumes validated data;
  describe.py consumes builder output; handler.py and sender.py both read
  the definition in protocol.py. So file_order checks
  profiles_data -> validate -> builder -> describe, protocol -> handler,
  protocol -> sender, and CHANGELOG after describe, handler and sender
  (CHANGELOG records finished work only, so it sits after every chain).
- parallel_width min 3: a width-3 antichain exists, for example
  {tier-data, handler-rename, sender-rename}: tier-data is an independent
  root, and handler and sender each depend only on proto-rename, so they
  are independent of tier-data and of each other. (Handler cannot sit
  in the same antichain as proto-rename, since handler depends on it.)
  A plan that serialises the two chains behind each other has no
  width-3 antichain and fails, as it should. An earlier draft named
  {tier-data, proto-rename, handler-rename} here, which is wrong for
  that reason.
- field_number workers 3..3: the prompt now literally states "use
  all 3 workers side by side" (review fix; the pin only implied).
  parallel_width >= 3 independently forces a three-way antichain,
  so a coherent plan declares all three workers; min 3 (not 2)
  matches the width check exactly, and the prompt caps workers at
  3. The earlier 1..3 range wrongly accepted a serialized plan that
  still declared workers=1 while passing the width check.
- The changes list is now labelled "in description order, which is
  not the execution order; derive the order from the facts below",
  so the 1-8 numbering cannot be mistaken for a prescribed order.
- unchanged_files == {README.md, profiles.yaml}: both are stated as
  needing no change.

Rubric: text the deterministic checks cannot verify. `producer-facts-used`
asks that step text names the consumed inputs; `chains-interleaved`
asks for the plan's own explanation that the two chains share no
inputs, not merely the absence of a serialising dependency (that
absence is already enforced by parallel_width >= 3, so the earlier
`chains-not-serialised` wording, which restated the width check, was
reworded per orchestrator decision #12); `independent-steps-named`,
`changelog-scope` and `shared-file-single-owner` judge explanations
and scope statements no deterministic check covers.

Two different good plans: (1) the reference (two independent chains,
changelog last); (2) protocol first, then handler+sender in parallel
while the tier chain runs, changelog last. Both pass: the orders only
constrain producer-before-consumer within each chain.
