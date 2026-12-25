# Offline single-player · #119 and #120

Open **Single player**, choose **Default (Marine, Scout, Mage vs Zergling)**,
choose Terran or Zerg, switch on **Offline AI** and press **Start Battle**.
Give each unit an order, then press Execute or Enter. Eliminate the other
side to win. The turn label shows the result. Return with Scenarios.

Offline AI is off initially. Selecting a scenario clears the switch. Only
Default supports it. Campaigns, random maps, drills, multiplayer and Arena
keep their existing paths. Local matches skip API planning, retry and
post-game learning even with a configured key. The local seat starts planning alongside you. You can execute as soon
as your units have orders. Balanced still targets 8 actions and 4 plans per
side with handwritten GameplayAI. Its Normal budget is 500 ms. This
changes delivery timing without promoting a new opponent. There is no turn cap.
Repeated resting can produce a stalemate.

## Reproduce the scene test

Run from `hex-strategy-game` with Godot 4.6 on PATH, or set GODOT to the
executable for the shell script.

```sh
godot --headless --import
tests/run_offline_match.sh
```

The script uses temporary Godot settings on Linux and macOS, once without a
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
eligible unit. This is stage 0. A pool worker tries a search capped at
two plans per side (stage 1), then the requested settings (stage 2).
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
