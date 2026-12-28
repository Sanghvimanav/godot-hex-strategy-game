# Development full-game openings and replay

This local fixture for [#127](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/127) exercises the simulation path for both factions. Its identity is `development_full_game`, `dev-v1`, `economy_elimination_v1`. All 64 openings are exposed for development. They are related variations of one map. They provide no independent validation, sealed confirmation or promotion evidence. See the [historical readiness review](full-game-readiness.md) and [separate sealed result](sealed-results.md).

## Inspect without playing

From `hex-strategy-game` after Godot 4.6 import, use a fresh temporary directory.

```sh
work=$(mktemp -d)
printf '%s\n' '{"mode":"inspect","seed":1}' > "$work/request.json"
godot --headless --path . res://tools/full_game_dev.tscn -- \
  --request="$work/request.json" --output="$work/opening.json"
```

The [runner](../../hex-strategy-game/tools/full_game_dev.gd) returns a family and an initial pure state. The output path must be unused. An identity request takes only `{"mode":"identity"}`. The [normal test suite](../../hex-strategy-game/tests/test_full_game_dev.gd) checks every start twice, collisions, distinct states, extraction, spawning, a scripted elimination on the cap, a synthetic two-turn seat swap and rejection of altered replay data.

## Opening design

The generator takes the radius-six board, unit roster and ten resource tiles of the Zerg vs Terran v2 scenario, removes display colors and reads health and initial energy from the game definitions. Unit IDs follow scenario order. The Base stays at (4, 0), the Excavator begins on crystal at (3, 0), and the Fester begins in a village at (−3, 1). The Scout starts on one of two villages. The Marine and Zergling each take one of four forward deployments. The low bit of seed minus one selects the stockpiles, the next two bits each select Marine and Zergling positions, and the high bit selects the Scout position.

Odd seeds test extraction from empty stores. Even seeds give **both** sides three people for immediate Scout or Zergling production. The two families share terrain. Scripted tests establish that these mechanics work. Whether a search exploits them, whether the matchups are balanced and how often a game resolves remain unmeasured. This suite extends beyond the [deployed Default roster](offline-match.md) and keeps its elimination rule. There are no command hexes. Simultaneous elimination draws. A safety cap leaves a surviving pair unresolved.

## Pair and replay contract

A `pair` request additionally requires integer `seed` (1–64), integer `max_turns` (1–100), `champion` set to `balanced` and `challenger` set to `balanced`, `selective`, `retain` or `vanguard_sentinel`. Selective and Retain require corresponding search diagnostics. Each uses handwritten GameplayAI with eight actions per unit and four plans per side. New seat instances plan independently from the same pre-turn world, first with the Challenger as Terran and then as Zerg. PureStateSimulator resolves the submitted orders jointly. Balanced, Selective and Retain keep their synchronous timings including observation and planning.

Only an explicit `--challenger vanguard_sentinel` uses the offline Expert planner. The settings come from the handwritten Arena Sentinel profile. This changes the opponent, leaving the development opening, elimination rules, cap and suite identity unchanged. The runner records the effective Challenger settings and five-second budget in each game. Each turn records the last completed stage (0 for legal rest, 1 for full root, 2 for Vanguard refinement), completion time in microseconds, root and total simulations for that published plan and visible enemy losses. The elapsed decision time includes waiting for worker completion or deadline and can exceed the publication cutoff. Discarded work is excluded from the simulation counts. Both play and replay update each Sentinel seat from its own pre-turn view and confirmed losses only.

The result adds both histories, seat labels and terminal facts to the opening and configuration. Keep raw states, orders, observation hashes and timings private. An `audit` request repeats the configuration and adds the pair as `record`. It regenerates the opening, reconstructs observations with separate sighting histories, matches each eligible unit to one legal order, replays the joint orders and compares the complete record. Success returns `{"verified":true}`. Observation hashes use PureStateHash. They serve a different purpose from the external first-state JSON digest.

Replay uses the same rules implementation as play. It checks legal orders and recorded state consistency. It checks Sentinel work bounds and reconstructs feedback. It cannot authenticate timings or work counts, prove which policy selected a legal order or independently establish fair information. An external evaluator still needs to verify execution and policy identity, review assumptions, test for hidden-state influence and assess representative coverage and resolution before any confirmation.

## Check the retained challenger locally

The [Python runner](../../hex-strategy-game/tools/full_game_dev.py) handles one mirrored pair, checks the state chain and asks Godot to replay both histories. Use a clean, committed checkout after [project import](checks.md). Set `GODOT` to the executable if needed. From the repository root, this two-turn fixture checks the retained joint edit against Balanced with both faction assignments.

```sh
umask 077
work=$(mktemp -d)
python3.11 -B hex-strategy-game/tools/full_game_dev.py \
  --out "$work/pair" --seed 2 --max-turns 2 --seconds 90 --challenger retain
python3.11 -B hex-strategy-game/tools/full_game_dev.py \
  --audit "$work/pair" --seconds 90
```

Use the same revision for replay. A failure preserves partial evidence and a stop reason in the new private output directory. Each invocation shares one wall-clock limit across its Godot subprocesses. The default pair uses Selective, 60 turns and 300 seconds. The explicit two-turn fixture above finished unresolved in both seats at `89ef2de` and an independent audit reproduced the report. It tests integration only. The revised search may evaluate an additional plan within its simulation cap, so equal caps can still mean different amounts of work.
