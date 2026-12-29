# Enhanced tactical proposal B (#236)

Use `tactical_policy.fit(corpus, output_dir, seed=11)` with the same verified
corpus, row limit, seed and epochs as `proposal_refit.fit`. Both optimize
conditional cross-entropy over the same legal orders and teacher teams.
Both start at zero, use full-batch CPU SGD and decode twice in legal order.
The seed records the condition. This optimizer uses no randomness.

The `tactical_enhanced_v1` checkpoint lists every coordinate in
`feature_order`. The first 19 are A unchanged, including its division by
four of movement health, energy and sight. The following keyword flags
default to true. Each adds its named fields in order. Divide each added
value by four, including absence and impossibility codes, with no clipping.
This fixed scale keeps four hexes, turns or hit points at one model unit
without estimating statistics from any evaluation split.

* `distances` adds 12 hex distances. At the origin, planned landing and
  order target, measure to home Command, enemy Command, nearest observed
  defender and nearest teammate. Teammates use current positions at origin
  and intended landings elsewhere. Missing neighbors count as −1.
* `coverage` adds eight [visible threat and support fields](spatial-coverage.md).
* `timing` adds ten [Command and ability turn bounds](spatial-timing.md).

Disable groups individually for fresh refits. Use A when all are off.
The loader checks group flags, scale, order and weight count. The shared
[proposal comparison](proposal-comparison.md) supplies planner settings.
Training reports include `feature_seconds` for all feature calls in that
invocation, included in preparation time and shared by its epochs. Native
`proposal_timing_usec.encoding` includes legal inputs and enabled added
fields. Inference includes A's base features, scoring and team decoding.

From an imported clean checkout run
`GODOT=godot python3.11 -m unittest -v ml.tests.test_tactical_policy`
with CPU PyTorch. The temporary synthetic checks use both seats and
fixed legal alternatives for the movement speed probe. They provide no
strength evidence or authorization for measured comparisons.
