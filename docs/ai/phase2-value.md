# L01 · Predict final seat score

This is an offline diagnostic for V2 tactical Command games. The predictor is separate from the C0 proposal recipe. It cannot select a stronger planner by itself.

## Inputs and targets

Use a completed, metered generation with the explicit outcome export. The private reader checks the approved manifest, allocation, frozen seed list, receipt and trace hashes. Earlier records without winners are ineligible. Never infer a winner from board geometry or termination reason.

Use the [verified generation pins](phase2-outcomes.md). Pass the reader's original and replay pairs to `phase2_value.fit(train, held, reservation, evidence=pins)` with `hex-strategy-game/tools` on the Python path. Both splits belong to the reserved training pool. The shared verifier requires the exact reference request, matching starting board, identical replay, complete legal orders for both seats, unique opening geometry across rotations, reflections and swaps, and disjoint seat observations. Fit on vanguard deployments. Hold back_line out of both Phase 2 fits. This internal holdout makes no claim of independence from older Phase 1 experiments.

Each pre-commit seat observation receives its game's final score. A winner earns one and the opposing seat zero. Explicit simultaneous captures and mutual elimination score one half for each. Unresolved turn limits are counted separately and supply no value examples. Every resolved seat-turn carries equal weight, so longer games contribute more examples.

## Model and report

The input vector contains an intercept, a Zerg seat indicator, then five values for own units and five for visible opponents. Each group contributes count divided by three, total health divided by nine, nearest distances to enemy and friendly Command divided by board diameter, and occupation of enemy Command. An empty group uses maximum distances. No order, simulation label, future result, or unobserved unit enters that vector.

The sigmoid model starts at zero and minimizes cross-entropy using 300 full-batch gradient updates at rate 0.5. The L2 gradient is 0.01 times each weight except the intercept. There is no held-out selection. Compare against each faction's mean training seat score. Report mean squared error, mean absolute error, and calibration per faction and overall. Ten equal-width score bins include the left endpoint and the last includes one. Expected calibration error averages each bin's absolute mean prediction gap weighted by its share of examples. Turns from one opening are correlated. These errors do not measure playing strength.

Retain both returned JSON dictionaries privately. The checkpoint records weights, format, recipe and ordered training trace digest. The report binds both split digests, checkpoint digest, counts, predictions by bin and elapsed seconds including validation. The outer experiment records source revision, generation lineage and charged work. Use the SHA-256 of the actual serialized bytes in the Godot descriptor, which can differ from the report's canonical JSON digest.

## Inference

Use `phase2_value.predict(checkpoint, state, inputs, turn)` for verified observations. In Godot use `position_value.gd` with a descriptor containing `path` and `sha256`. Loading returns an empty dictionary on failure. Pass only a GameplayAI observation or a successor simulated from that observation to `predict(checkpoint, view)`. It reapplies seat visibility and returns an expected score between zero and one. A negative return signals invalid input. Keep exact simulator terminal results authoritative.

After project import, run `GODOT=godot python3.11 -m unittest ml.tests.test_phase1_generation ml.tests.test_phase2_value` with Godot on PATH.

## L02 · Policy plus value in the shared planner

For reserved development comparisons use `proposal_comparison.preflight` with the identical proposal descriptor as both checkpoint and control, and the retained value descriptor as `value`. This leaves ordinary play unchanged. Both seats use Sentinel Expert with the same candidate limits, opponent model and 5,000 ms deadline. Both commit from their own pre-turn observations before joint resolution. A value comparison requires both seats to publish refinement, including its existing replayable deadline stop. Unavailable models preserve live rest or the last complete plan, but invalidate a measured comparison.

Add 500 times twice the predicted score minus 500 to each nonterminal leaf after tactical adjustments. This centers a draw at zero and bounds the adjustment by the objective weight. Apply the same rule to follow-up leaves, where the follow-up replaces the root score. Keep terminal results unchanged. Count predictions in the completed root and valid follow-up searches. Recheck one actual projected successor per turn with predictions against Python. Reconstruct both decisions and sampled states from observations in replay.

Score a win as one, draw or cap as half and loss as zero. Repeat with caps as losses. Resample opening means with both swaps together 10,000 times using seed 225 for descriptive 95% percentile intervals. Report resolved-only scores and caps separately by faction, plus decision times for each arm. No promotion inference follows from a small development comparison.

First living occupation of enemy Command at a turn boundary through turn five inclusive counts as a rush. Record ties and missing arrivals separately. Each occupied boundary with a reply gives one defense opportunity. A kill removes every prior occupant by death, a departure leaves a prior occupant alive elsewhere, and a hold retains the same unit. Censor new arrivals with no reply. Flag holds allowed by value where the same faction under policy alone killed an occupant on that opening. Review the replay before attributing a tactical regression since the positions can differ.
