# R01 synthetic control

[Question #250](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/250)
belongs to [comparison #245](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/245)
and [tracker #225](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/225).
The [versioned plan source](../../hex-strategy-game/tools/proposal_dry_run.py)
creates a schema 1 planned Experiment per clean revision. The date identifies
the template. No measured clock starts, evidence is attached or gate assessed.

After [setup and import](checks.md), run from a clean repository root.

```sh
PYTHONPATH=hex-strategy-game/tools "$PYTHON" -c 'import json, proposal_dry_run as p; print(json.dumps(p.r01_plan(), sort_keys=True, indent=2))'
GODOT="$(command -v godot)" "$PYTHON" -m unittest -v ml.tests.test_proposal_dry_run
```

The test regenerates and validates the plan before fitting and again after
replay. Keep outputs temporary and private. The verified fixture contains two
unique decisions per split and two copies of each. The repeated arm expands
only training rows according to their audited counts. Both arms take one
full-batch update from zero. Uniform repetition should preserve the mean
gradient up to rounding. Identical team orders are valid. The fabricated
Epoch 3 reference exercises the historical comparison separately. Its score
delta cannot isolate a data effect. Both seats use a single exposed turn,
so there is no win rate.

## Still pending

Separate activation and a new measured record linked to both issues must
precede any measurement. Freeze eligible sources, ordered decisions, labels,
legal choices, initialization, seeds, runtime, thinking budgets, costs,
sampling and stop rules. Stop on failed provenance or an unexplained mismatch
with the expected 356 rows and 178 distinct decisions. Inspect actual
multiplicities before attribution. Preserve original Epoch 3 separately.
Pin A by digest for compatible comparisons. Report full pairs by faction,
group swaps by opening for uncertainty, report caps and incomplete pairs
separately, and retain replay references. Keep sealed, human and independent
V2.2 evidence out. The small sample can only check the pipeline.
