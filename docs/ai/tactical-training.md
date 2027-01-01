# Tactical self-play inputs

The [generated pairs](tactical-openings.md) baseline uses Sentinel against
Balanced. Training uses `SelfPlayPairs` from
`hex-strategy-game/tools/tactical_training.py`. It accepts only training
openings and runs Sentinel in both seats. Both games share an opening and
can have identical decisions. Keep them together across splits. The role
names in the manifest distinguish seats only. The profile is
`tactical_self_play_v1`, with one roster entry. Baselines, public games and
one-turn rehearsals (including `tactical_self_play_fixture`) cannot qualify.

## Assembly

1. Reserve fresh training and validation seeds before generation. Retain prior
   allocations and declare all training ancestors. Use the
   [training plan](training-export.md) with private registry entries for every
   participating source. Set the challenger's `model_or_checkpoint` to
   `fresh` for an empty chain or to the current parent file's SHA-256.
2. Generation needs separate authorization and controller accounting.
   `SelfPlayPairs` has the same pair methods as `TacticalPairs`.
   After authorized generation, bind each complete `play.json` to the plan by
   filling the current training dataset's `trace_sha256` array with SHA-256
   hashes of the exact files, one per seed in reservation order. Preserve this
   finalized plan independently of the dataset. Its exact bytes matter.
3. On the same clean frozen checkout, call
   `export_pair(folder, plan_path, godot, log, checkpoint=None, remaining_seconds=30)`.
   The timeout applies to replay of this pair. Use an open text stream for
   `log`. Pass the private parent file as `checkpoint` if resuming.
4. Before consumption call `verify_pair(bundle, folder, plan_path, godot, log,
   checkpoint=checkpoint)`. Use its return value. It repeats preflight,
   verifies the registered file, replays the saved orders through Godot and
   requires exact agreement with the submitted bundle. As with the existing
   contract, the caller must protect the plan and maintain complete pool
   reservations. Replay checks published work bounds and board effects. It also repeats
   Sentinel search from each reconstructed observation to its published
   stage and refinement stop poll. Allow enough `remaining_seconds` for
   those simulations within the authorized budget. The 30-second default
   is intended for fixtures.
   It cannot authenticate the process that collected a file.

## Bundle

`training_export` is the v1 receipt including plan, ancestry and rules,
extended with `map_profile`, `seed` and `trace_sha256`. The `rows` list
contains both games in order, then turns from one, Terran before Zerg.

Only `state` and `inputs` may enter inference.

- `state` is the seat's pre-turn
  `GameplayAI.observe` view, with its own sightings and memory. Replay starts
  new observers for each game and applies filtered feedback after each turn.
- `inputs` comes from `src/battle/ai/proposal_inputs.gd` via
  `from_view(state)`. The flat `legal_actions` list contains all executable
  orders for this seat before pruning. `capabilities` maps observed unit
  IDs (strings) to sight range (`sight_range`) and `actions` keyed by action
  name, including passive abilities. These rule configurations expose range,
  damage, costs and effects even for currently unavailable abilities.
- `labels` contains the seat's `actions`, game `status`, `winner_group` and
  `termination_reason`. A turn limit has no value label. Submitted actions
  and final outcomes alone do not constitute supervised proposal targets.
- `source` contains `game_id`, `perspective_group`, `turn` and published
  `work`. A stage-zero fallback has no search preferences. Keep all rows for
  history, but exclude such decisions from search supervision.

## Proposal v1

Use only the rows returned by `verify_pair`. A stage-zero row has
`labels.proposal` set to null. Skip it even if the game ended in a win.
Older traces missing the new evidence cannot supply supervision.

- For completed search, `labels.proposal.version` is 1. Its `plans` array
  preserves root rank order. Each entry includes complete legal `actions`,
  the generator's `proposal_score`, and the search's `worst_case_score` and
  `average_score`. A `pruned` plan has only partial reply coverage. Its
  worst score is an upper bound. See `responses_considered` and
  `responses_total`.
- `selected_rank` indexes the plan matching `labels.actions` after any
  refinement. `refined` contains only finished deeper comparisons with
  zero-based root `rank`, `worst` and `average`. Keep them separate from
  root scores.
- Sentinel uses greedy selection (`exploration_profile`, `exploration_seed`)
  and no competitive distribution (`competitive_mixture` is null).
  The turn trace stores these targets in `proposals[side]` separately from
  `inputs[side]` and `views[side]`.

For a synthetic complete pair with one supervised turn per game, call
`ml.tests.test_tactical_training.synthetic_pair(folder, godot, search=True)`.
It returns the test plan path. Remaining turns use scripted fallback orders.

Run the synthetic checks after importing Godot.

```sh
GODOT=godot python3.11 -m unittest -v ml.tests.test_tactical_training
```

### Private synthetic refinement evidence v1

The registered Godot suite `tests/test_vanguard_depth.gd` shows how to opt
in for a synthetic decision. Pass one fresh collector from
`tools/refinement_evidence.gd` to both `Targets._repeat` and
`Targets.capture` in `tools/tactical_targets.gd`. Use a fixed seed
and poll, with zero meaning uninterrupted replay. For verification, pass
the saved JSON row and a **new** collector to `capture` with the independently
observed seat and settings. Omit the collector to disable capture.
The synthetic caller checks the same five-second limit for each decision
and replay with capture on or off. A timeout fails the check, even for an
expected rejection. The replay itself stops at the recorded poll.
Only the synthetic fixture opts in. Keep it out of live planning, training
exports, inference, inspection and public reports.

`refinement_evidence[side]` is independent of proposal v1. It binds the seat
and turn to the typed observation hash, JSON-normalized work and proposal.
For a complete comparison, `reply_ids` lists canonical hashes of modeled
orders in their common column order. Each row gives the root rank. Each
cell stores the hash of the first simultaneous successor and the final
score including any follow-up adjustments. Decode the lossless binary64
score with `cell.score_f64.hex_decode().decode_double(0)`. Take the minimum
and arithmetic mean in column order, then compare at proposal JSON precision.
Equal summaries can conceal different responses or successors. Keep the
original selected rank on a tie.

Replay checks the whole diagnostic against the repeated search. A missing
required record or any mismatch fails verification. Read `status` only
after verification. Legacy rows without the field and rest or root-only
decisions have unavailable cells. A deadline withholds the entire matrix
even when some proposal summaries survived. A no-contest has no matrix.
These records cannot recover historical cells, reveal the opponent's
intended order or certify original wall-clock timing.

Stop on a replay difference, information leak, extra simulation or deadline
violation. Disable capture and revert the reader and writer together.

## Shared proposal checkpoint (#208)

The first learner is a conditional linear model shared across factions. Each
example predicts a unit's selected order from **all** legal orders, conditioned
on the other selected orders from that search plan. It learns from completed
search, including refinement, without treating a partially evaluated plan as
an exact score. It does not estimate game value. The model uses observable
unit and action capabilities, visible contacts, Command distances and team
target relationships. No faction or unit identity is a feature. Godot supplies
legal orders and simulates the joint plan.

From Python 3.11 with CPU PyTorch and `hex-strategy-game/tools` on the import
path, pass the full generation in registration order. Keep all files private
and outside the checkout.

```python
from proposal_model import train
from tactical_training import export_pair

pairs = [(export_pair(folder, plan_path, godot, log, checkpoint=parent,
                      remaining_seconds=seconds_left()), folder)
         for folder in folders]
reports = train(pairs, plan_path, godot, log, output_dir, epochs=3,
                checkpoint=parent, remaining_seconds=seconds_left())
```

Here `parent` is None or a retained JSON file path. The caller supplies an
open log stream and `seconds_left()` from the authorized run's deadline.
Keep an external hard timeout. The learner checks remaining time between
rows, before training steps and before writing and passes it to each replay.
It calls `verify_pair` on every pair. Each epoch uses the same examples,
one full-batch CPU gradient step of size 0.25, and reports the resulting mean
conditional cross entropy (`loss`). Compare these training diagnostics separately
from held-out play. No optimizer history, shuffle or sampling is involved.

Each report contains `epoch`, `rows` (supervised seat decisions), `loss`,
absolute `path`, file `sha256` and generation `parent` digest or null.
Retain reports alongside their files and record the assessment and status
separately. The JSON file is both resumable state and native CPU export.
Use `resume=reports[0]` with the identical plan, pairs and parent to continue
through the requested total epoch in a directory without conflicting files.
Only newly completed epochs are returned. For a **new generation**, use
`checkpoint` with a fresh plan, new source and openings. Preserve the parent's
training registry entries exactly and prepend
`{"sha256": report["sha256"], "sources": [parent_source_id], "parent": report["parent"]}`
to the parent's ancestry.

### Gameplay and Arena

Add `proposal_checkpoint = {"path": path, "sha256": digest}` to Sentinel
settings for a two-sided tactical Command game. Use a trusted digest from the
retention record. An independent hash from an arbitrary download cannot
establish provenance. The default profile is unchanged. Use GameplayAI's
usual live seat or call `GameplayAI.choose_actions` on a seat observation.
A completed root has `diagnostics.learned_proposal` with `sha256`, `format`,
`input_schema`, `actions`, `score`, `legal_count` and `replaced`. A distinct team takes the last own
slot after reply selection, before simulation and pruning. The handwritten
evaluator, reply logic and simulation limits remain in force. Always reject
invalid decisions, rest fallbacks without a completed root or digest
mismatches as evidence of checkpoint play.

The picker and Arena resolve each retained entry to its path, verified
digest, model format and input schema. A report can pin `format` and
`input_schema` alongside the digest. Conflicting declarations block that
entry. Existing `tactical_orders_v1` files use the original 19 weights
and imply `proposal_inputs_v1` when the schema is absent. This schema
uses the player view, legal orders and observable capabilities.
The engineering fixture `synthetic_move_v1` requires that explicit schema
and uses a finite `move_bonus` in place of the weight array. It scores
each nonempty path with that bonus and all other orders with zero.
Both formats use the same two sweeps and candidate slot.

For linear parity checks, pass only `state` and `inputs` from a verified row to
`proposal_model.propose(state, inputs, json.loads(path.read_bytes()))`.
Its Godot counterpart in `res://src/battle/ai/proposal_model.gd` accepts
the same arguments after `load_checkpoint(descriptor)` returns a nonempty
dictionary. Both select in legal enumeration order and revisit each order
once with the team present. The reported score sums final conditional logits.

Run `GODOT=godot python3.11 -m unittest -v ml.tests.test_proposal_model`
after importing the project. The one-turn headless Arena fixture can also
load a retained JSON file. Pass the generated opening JSON, new result path,
checkpoint path and retained digest in that order after `--` to
`res://tests/proposal_arena.tscn`. This synthetic check does not measure strength.

## First local training generation

At `ccb439a`, Sentinel played both sides of 16 games on eight training
openings. The run produced **356 supervised seat decisions but only 178
distinct examples**. Each return game repeated the same observations,
capability and legal-action inputs, and selected team orders. Counting each
distinct combination once halves the sample. The learner used all 356
rows, giving every example the same weight twice.

Training from scratch cost 502 worker seconds and USD 0 in incremental
charges, including generation, export and replay verification. Mean
conditional cross entropy on those same rows fell from 2.29390 after epoch
one to 2.18675 after epoch two and 2.10478 after epoch three. The plan
specified epoch three for comparison in advance. The first two checkpoints
remain archived for resume and comparison. Training loss alone cannot
establish a gain in playing strength.

The [Experiment record](v2-pilot/records/exp-v2-training-ccb439a.json)
and [evidence manifest](v2-pilot/evidence/exp-v2-training-ccb439a.json)
preserve the run settings, measurements and checkpoint digests. The
planned record, accounting receipt and all 29 evidence files matched
their hashes at consolidation. Raw games, training examples and weights
remain outside the repository.

## Local play and review (#209)

Choose **Single player → Tactical 3v3** or **Arena Playtest → Tactical 3v3**.
The six [public formations](tactical-six.md) support both factions. This menu
starts on Sentinel. The existing Default and Arena choices remain unchanged.

1. Select **Load report…** and open a trusted local retention report, such
   as the pilot's `retained.json`. Use the report, not the weight file.
   The report is a JSON array of retained #208 entries with absolute `path`
   and lowercase `sha256`. To offer entries every time, put a copy of the
   report at `user://proposal_checkpoints.json`. The picker checks the file
   digest and model format and reads the epoch from the checked model.
   Inclusion in the report is the local operator's retention decision.
2. Select an epoch and digest under **Opponent**, choose a formation and
   faction, then **Start Arena Match**. Execute stops the local worker
   immediately. It publishes only completed stages within five seconds.
   If none is ready, the AI uses Rest. A changed file blocks launch and
   rematch. If it disappears during play the worker cannot publish a new
   checkpoint decision and the fallback is visible in the review.
3. After elimination, Command capture or the 60-turn cap, select a turn on
   the result screen. Compare the learned proposal, selected plan, ranked
   alternatives and their worst tested replies against the submitted human
   orders, losses, surviving units and Command outcome. These are live
   search predictions of dangerous counters, without reply probabilities.
   A partial row has incomplete reply coverage. Root scores precede deeper
   refinement. Rest has no search evidence.

The local `user://arena_playtests/<game>/trace.json` records the configured
identity in `source.policy_identity`, actual per-turn `ai_variant`, timing,
diagnostics and submitted orders. Human sessions are private diagnostics
excluded from training and evaluation. To verify the interactive path run
`GODOT=godot bash tests/run_preview.sh` from `hex-strategy-game` after import.
The isolated synthetic fixture caps a game at two turns, checks early
submission and a completed search, replays the saved orders and exercises
the review and stale-file refusal.
