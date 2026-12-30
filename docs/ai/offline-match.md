# Offline single-player · #119 and #120

Open **Single player → Default (Marine, Scout, Mage vs Zergling)**.
Offline AI starts enabled with **Sentinel → Expert** (5 seconds). Choose
Terran or Zerg and press **Start Battle**. Give each unit an order, then
press Execute or Enter. Eliminate the other side to win. The turn label
shows the result. Return with Scenarios.

To restore the previous opponent, select **Balanced → Normal** (500 ms).
Turn **Offline AI** off for ordinary single player. Only Default supports
this switch. Campaigns, random maps, drills and multiplayer keep their
existing paths. [Arena Playtest](sentinel-demo.md) has its own picker.

Local matches skip API planning, retry and post-game learning even with a
configured key. The local seat starts planning alongside you. You can
execute as soon as your units have orders. Sentinel publishes a complete
root search and then a refinement. Submitting before either finishes can
yield legal rests. Replaying a previous turn pauses Execute until playback
finishes. Clicking a stack only lists units visible to your side.
There is no turn cap. Repeated resting can produce a stalemate.

## Reproduce the scene test

Run from `hex-strategy-game` with Godot 4.6 on PATH, or set GODOT to the
executable for the shell script.

```sh
godot --headless --import
tests/run_offline_match.sh
```

[The offline match smoke test](../../hex-strategy-game/tests/run_offline_match.sh) uses temporary Godot settings on Linux and macOS, once without a
key and once with a dummy key and an empty model. The scene refuses to read
existing credentials. It checks the real picker, scripted drill selection,
both seats, legal orders by stable ID, duplicate planning and submission
signals, replayable turn execution and terminal UI. The Terran player casts
the Mage's adjacent attack whenever possible. Other units rest. On the
original #119 build, Terran won on turn 6 with the human playing Terran
and turn 2 with the human playing Zerg. These are smoke fixtures only.

## Integration points

- `Scenarios.offline_opponent` decorates only the selected local Default
  scenario. `battle.gd` mounts `OfflineMatch` before starting the first turn.
- `offline_match.gd` requests one observation-based GameplayAI decision per
  turn on planning start. The live board holds human orders only until
  `commit()` in the shared button and keyboard execution path. Planning completion only enables Execute.
- After animations and before the next plan, `turn_resolved(turn, state,
  actions, decision, outcome)` includes the final turn. The authoritative
  state and submitted actions can contain private information. Filter them
  before showing any diagnostic to the player. Nonmovement scene paths can
  include derived attack footprints. Normalize them to empty arrays when
  comparing with pure orders. A board edge can clip splash cells. In that
  case the controller checks a complete Rest set and records it with
  `fallback = "live_options"` without the rejected search scores. The decision contains the pre-turn observation.


## Interruptible planning · #120

Use one `preload("res://src/battle/ai/interruptible_planner.gd").new()` per
local handwritten seat. Call `start(world, match_id, turn, ai, human, settings,
budget_ms)` at planning start, `commit(match_id, turn)` on Execute and
`cancel()` on scene exit. Stale and duplicate commits return an empty
dictionary. `completed_stage()` exposes only a number while planning.

The main thread freezes GameplayAI's observation, strips fixed orders,
retains the unit definitions and prepares legal Rest orders for every
eligible unit. This is stage 0. For Balanced and Selective preview, a pool
worker tries a search capped at two plans per side (stage 1), then the
requested settings (stage 2). Sentinel uses a full root search for stage 1
and refinement for stage 2.
Each completed stage replaces the prior result only before the monotonic
cutoff. A mutex guards publication and commitment. Search checks for
cancellation after candidate generation and between replies. A running
operation may finish after submission, but it cannot publish late.
PlanningTasks reaps completed jobs between frames and drains outstanding
work only on application shutdown.

The revealed decision includes `completed_stage`, `settings` for that stage,
`observation`, `actions`, `diagnostics`, `fallback` (empty, `rest` or
`live_options`), `budget_ms`, `completed_usec` from start until the chosen
result became available, `elapsed_usec` until submission and `early_submit`
(before the deadline). Replay a search via `GameplayAI.choose_actions` on
the recorded observation and stage settings. Rebuild a fallback with
`rest_orders(observation, ai)`. Scheduling can change which stage finishes.

The smoke above exits a battle during planning, interrupts a wide search
after stage 1, rejects duplicate and stale submissions, and checks a
zero-budget turn. It also checks instant commitment, UI frames while
waiting through the Normal deadline, both seats through elimination and
reproduction of the chosen orders. The wide search is a cancellation
fixture only. The script prints startup and mid-search commit times in
microseconds.

## Selective preview · #121

V1.2 found [no qualifying Challenger](t11.md). This experimental option lets
you try selective second turns and [inspect mistakes](mistake-review.md). It has no demonstrated
strength advantage. Both routes use local handwritten GameplayAI with
8 actions and 4 plans per side, `selective_depth = true`, and the same
interruptible planner. Difficulty changes the time ceiling. Increasing it
has no effect once stage 2 finishes.

- In Single player choose Default, leave Offline AI on and switch Sentinel
  to Selective preview. Either faction works. Campaigns, random and
  debug maps, drills, other ordinary scenarios and multiplayer are unsupported.
- In Arena Playtest choose Selective preview under AI variant and set
  Preview difficulty. It replaces the profile control and works with either
  faction on the fast seed list. Handwritten/Vanguard Sentinel is preselected.
  Select Handwritten and Balanced to restore the original Balanced search.
  Neural and LLM still require their usual setup. Arena retains command
  hexes, the turn limit and its existing local playtest export. In preview,
  planning completion only enables Execute. The export and adjudication use
  the actual orders frozen on Execute. The review UI is ordinary-only.

### CPU check

Godot 4.6 stable headless on Apple M1 Pro, local CPU, USD 0 incremental.
Scope declared before timing at the #120 integration base `329ff6d` with the
preview settings and timing harness included in `b9d9ff9`. No training,
confirmation, game strength comparisons or external services. Four opening
positions per level (Default and Arena 1701, both AI seats). One immediate
commit and five timed trials per position, capped at 16 immediate and 80
timed decisions total. One timed trial waits through the deadline, four
submit on reaching stage 2 or the deadline. Results include fallback
preparation and both searches, measured from start to publication of the
last accepted result. Nearest-rank p50 and p95 use the 20 timed trials.
An early timed submission means commitment before the deadline. It can
happen when full search finishes early.

| Level | p50 ms | p95 ms | Published late | Stage 2 missed | Early timed | Immediate early |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Easy 100 ms | 75.867 | 96.197 | 0/20 | 9/20 | 7/20 | 4/4 |
| Normal 500 ms | 92.213 | 134.115 | 0/20 | 0/20 | 16/20 | 4/4 |
| Hard 2 s | 90.870 | 129.776 | 0/20 | 0/20 | 16/20 | 4/4 |
| Expert 5 s | 95.751 | 138.456 | 0/20 | 0/20 | 16/20 | 4/4 |

All nine Easy misses used stage 1. No timed trial needed Rest fallback.
These figures describe accepted work on two openings. They exclude player
waiting time, canceled work after the cutoff, rendering and animation.
Later turns and slower devices may use the fallback more often.

Run from `hex-strategy-game` after import. Each script uses isolated settings.

```sh
tests/run_preview.sh
tests/run_preview.sh dummy
tests/run_preview.sh measure
```

The smoke checks picker bounds, a Default Expert submission and both Arena
seats on seed 1701 with a two-turn test limit. It duplicates planning and
Execute signals, submits immediately and after Normal's deadline, and
compares both resolved states with simulations of the submitted orders.
The optional measure flag adds the timing protocol.
