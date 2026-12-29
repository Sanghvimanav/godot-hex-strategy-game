# Learned proposals versus frozen Sentinel (#211)

Use `hex-strategy-game/tools/proposal_comparison.py` with a retained
[#208 checkpoint](tactical-training.md#shared-proposal-checkpoint-208).
The experiment asks whether at least one challenger decision changes on
the predeclared sample of six unfamiliar validation openings. Each opening
has two games with factions swapped. Freeze the seeds, checkpoint, code,
hardware and time limit before any comparison. Keep all evidence private.

## Supervised interface

V2.1 records retain their original plans for replay at the recorded revision.
They cannot authorize a new comparison. The synthetic
`rehearse(folder, godot, checkpoint)` uses exposed seed 20001 only and
requires no fresh allocation.

1. Prepare the complete private [opening ledger](tactical-openings.md)
   for [V2.2A reservations](../../hex-strategy-game/tools/tactical_reservations.py).
   Set `allocation = dict(pool=pool, pools=pools, history=history)`.
   Choose `development`, `diagnostic` or `selection` for `pool`. Map each of
   those names plus `training` and `v22` to a nonempty list of initial states
   in `pools`. Map `rehearsal`, `calibration`, `comparison` and `reserved` to
   lists of previously used or allocated initial states in `history`.
   Include empty lists for categories without prior use. The operator
   supplies all local history and verifies checkpoint ancestry.
2. From a clean imported checkout, call
   `plan = preflight(godot, seeds, seconds_cap, checkpoint, **allocation)` with
   `checkpoint = {"path": str(private_absolute_path), "sha256": retained_digest}`.
   Each seed must belong to the chosen pool. Public formations, known
   exposures, prior reservations and independent V2.2 openings stay excluded
   across rotations, reflections and relabeling. Bind the plan, including the
   pool and allocation digest, to the Experiment record. Keep paths private.
3. Only under separate activation and admission, reserve two games before
   each `run_pair(plan, seed, folder, godot, remaining_seconds, authorized=True, **allocation)`.
   Supply the current ledger. Any change to the frozen allocation or prior
   history blocks dispatch and requires a new preflight.
   Use a new absolute Path outside the checkout. The controller owns unique
   dispatch, cumulative costs, monitoring and the external hard timeout.
   Each run includes full replay. Charge failures and retain partial output.
   Never treat a missing receipt as zero cost or automatically retry.
4. Bind each `attempt.json` and its `play.json` digest externally. Run
   `report(plan, folders)` over **all** attempted folders. A missing pair,
   failure, overrun or fixture is inconclusive. For an independent audit at
   the same revision, use `verify_pair(plan, folder, godot, remaining_seconds)`.
   Replay recomputes both searches, orders, feedback and board outcomes.
   It checks timing bounds but cannot authenticate measured clocks.
   No comparison rows are training data.

## Interpretation

The two live seats use the same 5,000 ms interruptible planner, 4×4
root limits, handwritten evaluator, reply logic and 60-turn cap.
Only the challenger enables the checkpoint. Missing root work, invalid
weights and mismatched digests fail the pair. Live decision times include
inference. Worker elapsed time also includes replay and offline analysis.

For each challenger turn, a separate Sentinel search receives the same
pre-turn observation, published stage and refinement stop poll, with the
checkpoint removed. Its orders never enter simulation of the actual game.
Pruning and early completion can change simulation counts. The saved
`control` field is this counterfactual. Its `elapsed_ms` contributes to
`timing.matched_control` in the report. The live opponent contributes
`timing.control` and the control game outcomes.

Use `by_game` seed, `sentinel` (challenger faction) and one-based
`first_change` to locate a turn in `play.json`. Compare its `learned.sha256`
with the retention record, inspect `learned.actions`, `proposals[side]`,
`control.candidates`, `control.actions` and submitted `<side>_actions`.
Candidate sets and final orders ignore ordering between units.
`learned_selected` includes proposals already in the handwritten set.
Zero order changes is a negative result on this sample. Check duplicate
proposals first, then pruning, reply scores and completed refinements.
An observed change shows influence only. Review both factions, captures,
eliminations, caps, timing and changed decisions before V2.2. Six openings
cannot qualify strength or justify a default change.

After import, run the synthetic one-turn checks with
`GODOT=godot python3.11 -m unittest -v ml.tests.test_proposal_comparison`.

## Synthetic hex CNN check (#239)

Run `GODOT=godot python3.11 -m unittest -v ml.tests.test_spatial_policy`
from a clean, imported checkout with CPU PyTorch. The temporary
`tactical_hex_v1` export uses double precision. Both seats must match
training features and scores with absolute and relative tolerances of
1e-6, and match team actions exactly. The fixture also checks early
submission and replays a one-turn pair. It makes no strength claim.

Use the same retained path and SHA-256 in the local proposal picker and
Arena. Godot loads the weights directly. Sentinel remains the default.
The CNN sums observed condition and ability stats for shared cells and
uses separate own and enemy occupancy flags.

`proposal_timing_usec` in search diagnostics and the comparison turn
records checkpoint loading, encoding the legal inputs and board, inference
(including option construction and team decoding), and remaining root
search. The planner's completed time also includes publication overhead
and any refinement. Replay checks the recorded bounds without requiring
identical wall time.

## C0 attention check (#240)

The same test command exercises both `tactical_hex_v1` variants.
`spatial_policy.fit` defaults to the retained CNN architecture (29,340
parameters). Pass `attention=True` in a separate output folder for the
30,780-parameter hybrid. Match the corpus, prefix length, epochs and seed.
Both start with identical shared layers. The attention flag and extra
weights are bound by the checkpoint digest. Resuming across variants fails.

Each actor queries the observed units and both Command hexes with one
12-wide scaled dot-product head. Each token includes its convolved cell,
axial location, player-relative role and individual condition and mechanics
(zero for Command). Hidden, absent and remembered units have no tokens.
The weighted value augments the source embedding before option scoring.
Both models use the same legal actions, imitation labels and team decoder.

`spatial_policy.compare_attention(corpus, cnn, hybrid)` takes two retained
descriptors and returns matched training settings, checkpoint digests,
parameter counts, the internal holdout count and row IDs where proposed
teams differ. It runs no search. Its `native_macs` totals count dense
matrix and attention multiply-accumulates for those native decodes,
excluding activations, pooling and other elementwise work. Use recorded
phase timings for observed runtime. A changed team indicates influence
only. The synthetic check neither selects a model nor authorizes a run.
