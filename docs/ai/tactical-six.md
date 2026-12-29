# V1 tactical Command comparisons

The six public formations in `tactical_six_v1` test combat, defense and Command capture. Each has two games. Sentinel plays Terran first and Zerg second against Balanced on identical starts. These twelve games can expose a tactical failure. They cannot establish faction balance, transfer or promotion eligibility. Keep them out of training. Historical [economy Command](economy-command.md) and [elimination](economy-transfer.md) comparisons retain their original rules and identities.

The [mirrored results](tactical-six-results.md) show seven Sentinel wins, four losses by Command capture and one unresolved game on Reserve.

## Formations

The table gives axial coordinates on a radius-six open board. For each column the Terran unit starts at the listed cell and its Zerg counterpart starts at the opposite cell. For example, in Contact the Scout starts at (2, −1) and the Hydralisk at (−2, 1). The Terran Command hex is (6, 0) and the Zerg Command hex is (−6, 0). Each counterpart has the same distances to its own and opposing objectives.

| ID | Formation | Marine / Zergling | Scout / Hydralisk | Excavator / Shardling | Tactical question |
|---|---|---|---|---|---|
| 1 | Contact | (1, 0) | (2, −1) | (2, 0) | How does the front line handle immediate contact? |
| 2 | Column | (2, 0) | (3, 0) | (4, 0) | Can support keep pace down the center? |
| 3 | Pincer | (2, −3) | (1, 3) | (3, 0) | Do the separated wings regroup or race? |
| 4 | Echelon | (1, 1) | (3, −1) | (5, −2) | Can staggered units coordinate their approach? |
| 5 | Screen | (3, −2) | (3, 2) | (2, 0) | Can the wings cover an exposed worker? |
| 6 | Reserve | (1, −1) | (2, 1) | (5, 0) | Does the rear unit defend the objective? |

The [worker](../../hex-strategy-game/tools/tactical_six.gd) reads normal health, energy and abilities from the game. Both stores and the resource map are empty. There is no Base or Fester. No recruitment, mining, spawning or evolution is available. The [adapter](../../hex-strategy-game/tools/tactical_six.py) checks each start independently and replays both seats through the shared Command worker.

Each side gets five seconds per decision. The simulator resolves the entire joint turn before checking elimination and Command capture, including on turn 60. A capture requires the same living attacker on the enemy Command hex at both boundaries of a turn. Simultaneous captures or simultaneous eliminations draw. Elimination takes precedence over a single capture. Games still open after turn 60 remain unresolved.

## Checks and local use

From the repository root with Python 3.11 and Godot 4.6, run the one-turn fixtures and replay rejection checks. These use a separate fixture identity.

```sh
export GODOT="$(command -v godot)"
"$GODOT" --headless --path hex-strategy-game --import
python3.11 -B -m unittest -v ml.tests.test_tactical_six
```

For a separately authorized supervised comparison, use a clean revision and a new directory outside the checkout. The shared local ledger limits a run to one hour, twelve games and zero incremental spend.

```sh
OUT="$HOME/arena-results/tactical-six-$(date +%Y%m%d-%H%M%S)"
python3.11 -B hex-strategy-game/tools/tactical_benchmark.py --artifact-dir "$OUT" --godot "$GODOT" --authorize-local-run
```

Read `report.json` from Sentinel's perspective. Check outcomes by formation and faction, termination reasons and decision times. To rebuild the comparison from saved orders at the recorded revision without planning, run

```sh
python3.11 -B hex-strategy-game/tools/tactical_benchmark.py --artifact-dir "$OUT" --godot "$GODOT" --verify
```

Replay checks observations, legal orders, state transitions and outcomes. It shares the simulator and cannot independently authenticate planner identity or elapsed time.
