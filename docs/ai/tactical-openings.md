# Generated tactical pairs

`hex-strategy-game/tools/tactical_openings.py` supplies the V2.0 tactical
catalogue. Each opening uses a radius-six board, Command capture and elimination.
The six units and starting stats match the [public six](tactical-six.md).
Neither faction starts with stores, resource tiles or buildings. Godot checks
legal actions at setup and validates each submitted order against the player's
view and the authoritative world.

| Pool | Seeds inclusive | Families by deployment distance from center |
| --- | --- | --- |
| training | 10001–11623 | vanguard has a unit at distance one, back_line has all units at least three away |
| validation | 20001–20717 | nearest unit at distance two, deep_wing reaches five and midfield stays within four |

The catalogue removes all rotations and reflections of earlier deployments,
including the public six, ignoring unit identity. It assigns unit order and
seed order by digest. Exhaustion requires a new catalogue version. Keep
allocations in the caller's provenance ledger across generations.

- `seeds(pool)` returns a range. `opening(seed)` returns a fresh dictionary
  with `seed`, `pool`, `family`, `geometry_sha256` and `initial`.
- `reserve(training, validation)` checks two sequences of seeds and returns
  the corresponding openings in that order. Pass previous allocations along
  with new ones to catch reuse. This function has no persistent state.
- `TacticalPairs().rehearse(folder, godot, seed)` writes a synthetic one-turn
  pair to `rehearse.json` in a new empty absolute directory. The profile is
  `tactical_generated_fixture`. Rehearsals cannot establish strength or
  supply training data. Treat exercised seeds as exposed when allocating
  unfamiliar evaluation starts.
- The existing `play_pair(folder, godot, revision, seed, remaining_seconds, log)`
  interface uses `tactical_generated_v1`, capped at 60 turns, and writes
  `play.json`. Dispatch requires separate authorization. The first-game
  sidecar alone is incomplete.
- `replay_saved(folder, godot, revision, remaining_seconds, log, fixture=False)`
  reopens a pair, rebuilds its seed and verifies both histories through Godot.
  Use `fixture=True` for rehearsals. These methods return the existing
  `(manifest, traces)` tuple. Raw JSON includes the five opening fields,
  suite, cap, roster and games. Per-turn `simulation_usec` measures only the
  authoritative turn resolution, excluding search and export. Replay checks
  recorded timing bounds, without reproducing wall-clock measurements.
  Bind the saved bytes and revision separately for provenance.

Run the synthetic checks after importing Godot from the repository root.

```sh
GODOT=godot python3.11 -m unittest -v ml.tests.test_tactical_openings ml.tests.test_tactical_six
```
