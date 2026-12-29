# R02 synthetic tactical comparison

[Question #251](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/251)
uses the [shared P1 comparison](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/245)
and [tracker #225](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/225).
After [setup and import](checks.md), run on a clean revision.

```sh
PYTHONPATH=hex-strategy-game/tools "$PYTHON" -c 'import json, proposal_r02 as p; print(json.dumps(p.r02_plan(), indent=2))'
GODOT="$(command -v godot)" "$PYTHON" -m unittest -v ml.tests.test_proposal_r02
```

The [rehearsal](../../hex-strategy-game/tools/proposal_r02.py) keeps the
Experiment planned. It fits A and B from zero on the same two distinct
training decisions. Both exports must reproduce the CPU choices in both
seats. Giving the simulator private orders must leave B's proposal and
submission unchanged. Temporary descriptors identify both checkpoints by
digest. Keep the entire report temporary.

Each Terran probe resolves every legal team against a Zerg rest reply.
Movement range and energy change whether the defender can dash home
instead of drawing by simultaneous Command capture. Moving support requires
a target swap. Defender distance and sighting age admit a shared best team.
A missed response means unchanged submitted orders when the two sets of
best teams are disjoint. An unnecessary switch means orders changed despite
a shared best team. Neither flag alone establishes a tactical error. Inspect
each verdict, selected outcome and casualties alongside the best alternatives.

## Pending separate activation

Link a fresh measured record to #225 and #245 before any comparison.
Freeze corpus, checkpoints, seeds, sample size, controls, costs, stop rules
and treatment of incomplete games. Report whole-set gains and regressions,
tactical errors and comparable feature timings for both models. Group
swaps by opening for uncertainty, retain faction scores, caps and replay
references, and keep inconclusive and negative outcomes. Reserve individual
feature attribution for #248. The 178-example sample checks the pipeline only.
Exclude V2.2 openings, sealed evidence and human traces.
