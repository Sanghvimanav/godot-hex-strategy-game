# Economy Command evaluation

Use `TransferSuite(command=True)` for `economy_command_v1` (Arena suite 2). The default `TransferSuite()` retains [elimination-only rules](economy-transfer.md) for historical evidence. These suites require separate approval and evidence. Keep the prior attempt consumed.

The [worker](../../hex-strategy-game/tools/economy_transfer.gd) retains the radius-six economy layouts, starting stores, mirrored factions, Sentinel and Balanced settings, five-second decision limit and 60-turn cap. After deployment, `PureStateCommandHexRules.ensure_command_hexes` assigns opposite back edges from the armies' starting positions. The [adapter](../../hex-strategy-game/tools/economy_transfer.py) reconstructs the axis from the deployment centroids. Exposure checks compare unit and resource geometry across both suites, even when Command differs.

Each seat observes both objectives. The simulator resolves both orders together. The same living unit must occupy the enemy Command hex at both boundaries of a complete turn. Simultaneous captures draw. Elimination takes precedence over a single capture and simultaneous elimination draws. All these results count through turn 60. Remaining games are unresolved. Replay reconstructs both views, orders, capture flags and terminal evidence. It shares the simulator and cannot independently establish policy origin or timing.

After importing Godot 4.6, with `godot` on PATH, run the public fixtures from the repository root.

```sh
GODOT="$(command -v godot)" python3.11 -B -m unittest -v ml.tests.test_economy_command ml.tests.test_economy_transfer
```

The public Command rehearsals use reserved starts 102 and 104 with one and three turns under `public_command_rehearsal`. A separate synthetic hold test moves units onto objectives and replays fallback orders. These checks cannot qualify a policy or estimate the resolution rate. An independent evaluator can use `TransferSuite(command=True).replay_saved(pair_folder)` on the approved checkout to audit a saved pair without running the planners.
