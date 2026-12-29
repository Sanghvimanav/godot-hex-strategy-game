# P1 synthetic comparison

[Comparison #245](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/245)
under [#226](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/226)
keeps four separate versioned Experiment records linked to
[tracker #225](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/225).
All remain planned. A04, P01, T01 and T02 supply the shared architecture,
runtime and diagnostic checks. Measurements and the P2 recommendation are pending.

| Question | Schema 1 plan source | Synthetic check |
|---|---|---|
| [R01 #250](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/250) | [r01_plan](../../hex-strategy-game/tools/proposal_dry_run.py) | [A versus repeated refit and separate Epoch 3 stand-in](r01-dry-run.md) |
| [R02 #251](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/251) | [r02_plan](../../hex-strategy-game/tools/proposal_r02.py) | [B versus A](r02-dry-run.md) |
| [R03 #252](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/252) | [r03_plan](../../hex-strategy-game/tools/proposal_r03.py) | [C0 versus A and C0 versus B](r03-dry-run.md) |
| [R04 #253](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/253) | [r04_plan](../../hex-strategy-game/tools/proposal_r04.py) | [Each proposal slot versus disabled](proposal-r04.md) |

After [setup and import](checks.md), run from the clean repository root.
The first command prints the four plans at HEAD. The second runs the
[consolidated rehearsal](../../hex-strategy-game/tools/proposal_p1.py)
with temporary local checkpoints, reports and replays.

```sh
PYTHONPATH=hex-strategy-game/tools "$PYTHON" -c 'import json, proposal_p1 as p; print(json.dumps(p.plans(), indent=2))'
GODOT="$(command -v godot)" "$PYTHON" -m unittest -v ml.tests.test_proposal_p1
```

## Fixed conditions

One replay-audited synthetic corpus supplies eight rows. Each decision occurs
twice. Train on two distinct decisions from 10201 and hold out the two from
10203. Use seed 225, one full-batch update and the same ordered examples,
legal options and teacher orders. Compare checkpoint digests across refits.
Use two decoder sweeps and the same CPU Sentinel planner with handwritten
evaluation, 4×4 root search, replies and 5,000 ms per seat. Check CPU scores
within 1e-6 absolute and relative tolerance and require exact proposal orders.
Run the [five paired probes](tactical-puzzles.md#paired-tactical-facts)
against Zerg rest. For each arm and with proposals disabled, also replay
the [ten tactical puzzles](tactical-puzzles.md) for both factions against
their fixed scripted replies. Inspect direct and indirect
order changes, unchanged submissions, pruning and fallback alongside outcomes.

Keep the exposed one-turn swaps on 20001 separate from the additional
[terminal fixture](../../hex-strategy-game/tests/proposal_finish.gd).
The latter reuses the same seed and roster, moving the Marine in the public
Contact formation onto Zerg Command. For each model, both games must finish
by capture on the first resolved turn and reproduce from saved orders and
recorded work. These six finishes exercise adjudication and replay only.
Neither fixture supplies a match score.

Use one local worker, zero incremental spend and zero measured games.
Allow 30 seconds per fit and 45 seconds per fixture rehearsal, including
each terminal swap and replay. Stop on failed provenance, controls, parity,
legality, replay or timeout. Never score caps or incomplete fixture pairs.

## Before measurement

Obtain separate activation under [#103](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/103)
and #226. Link fresh records to #225 and #245 with frozen corpus and
checkpoint digests, held-out starts, seeds, sample size, hardware, cost
limits and stop rules. Keep historical Epoch 3 immutable and exclude human,
sealed and independent V2.2 evidence. The 178 distinct pilot examples
can check the pipeline only. Report matched games by faction, uncertainty
grouped by opening, caps and sensitivity, incomplete pairs, inference
costs, search work, tactical errors and private replay references. Explain
negative and inconclusive findings, including score changes that never
affect play, before recommending P2 tests.
