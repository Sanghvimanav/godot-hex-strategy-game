# Opponent order diagnostic (#265)

Use the [verified generation pins](phase2-outcomes.md) and call
`phase2_replies.prepare(train, held, reservation, evidence=pins)`. The shared loader checks
the original/replay pairs, catalogue reservation, order legality, actor
completeness and isolation of vanguard training from back-line holdout.
Only the reference games are eligible. Serialize the returned dictionary to
a private JSON file. The Godot worker trusts this verified input. It is
also usable with synthetic fixtures for tests.

Within an approved experiment, dispatch one worker for the batch.

```sh
"$GODOT" --headless --log-file "$log" --path hex-strategy-game \
    res://tools/phase2_replies.tscn -- "$input" "$output"
```

Use fresh absolute paths. Reject script errors, nonzero exit, incomplete
output or an exceeded deadline. Keep the inputs, model and decision records
private. The aggregate report is keyed by observer faction and visibility
of actual order-giving opponents (none, partial, full). An empty order set
counts as none. Verify two decisions per held turn and one audit per arm
per decision. A 60-turn game has at most 120 matched decisions, 960 search
simulations and 240 one-turn audits. Charge the entire process separately
from per-decision timings.

## Fixed comparison

Fit one categorical count table from visible opponents' actual orders.
Condition on observed maximum health and energy, energy capped at three
and distance at most two from our Command. Predict action key, tactical
intent and signed endpoint progress toward our Command. Sum log counts
with add-one smoothing across actors. Context denominators are constant
within each candidate set. Preserve source order on ties. This empirical
fit has no optimizer or checkpoint dependency.

Both arms call GameplayAI on the same frozen seat view. Use eight actions
per actor, two plans per side and five seconds per decision. The learned
arm selects as many replies as the handwritten arm from the same source
pool of up to eight plans, before counter conditioning. This can change
our own proposals too. Keep the evaluator handwritten. Compare total
microseconds and search simulations, including any pruning. Replay a
single decision at a time. No arm receives the opponent view, played
orders or terminal outcome during prediction.

## Reading the report

- Divide covered by visible_orders for exact per-actor coverage, including
  path. Mean negative log likelihood in nats uses 90% uniform mass across
  searched replies and 10% uniform mass across that actor's observed legal
  menu plus one other category. Lower is better. With no visible orders,
  likelihood is undefined. Hidden orders are counted separately.
- Divide joint_hits by decisions for exact team coverage, including hidden
  orders. Compare changed_replies and changed_choices as unordered sets.
- After choosing, join both own rosters for the active tactical board.
  Resolve the selected plan against the actual opposing orders via
  PureStateSimulator. A missed danger is an absent joint reply causing
  immediate defeat, an enemy alive on our Command or an own casualty.
  Count each such decision once even when the individual indicators overlap.
  These are one-turn associations. They cannot establish avoidability,
  match strength or promotion readiness.

After project import, run `GODOT=godot python3.11 -m unittest ml.tests.test_phase2_replies`
for the public fixture.
