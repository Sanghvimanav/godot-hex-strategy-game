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
   reservations. Replay checks published work bounds and board effects.
   It cannot authenticate the process that collected a file.

## Bundle

`training_export` is the v1 receipt including plan, ancestry and rules,
extended with `map_profile`, `seed` and `trace_sha256`. The `rows` list
contains both games in order, then turns from one, Terran before Zerg.

- Only `state` is an inference input. It is the seat's pre-turn
  `GameplayAI.observe` view, with its own sightings and memory. Replay starts
  new observers for each game and applies filtered feedback after each turn.
- `labels` contains the seat's `actions`, game `status`, `winner_group` and
  `termination_reason`. A turn limit has no value label. Submitted actions
  and final outcomes alone do not constitute supervised proposal targets.
- `source` contains `game_id`, `perspective_group`, `turn` and published
  `work`. A stage-zero fallback has no search preferences. Keep all rows for
  history, but exclude such decisions from search supervision.

Run the synthetic checks after importing Godot.

```sh
GODOT=godot python3.11 -m unittest -v ml.tests.test_tactical_training
```
