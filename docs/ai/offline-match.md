# Offline single-player · #119

Open **Single player**, choose **Default (Marine, Scout, Mage vs Zergling)**,
choose Terran or Zerg, switch on **Offline AI** and press **Start Battle**.
Give each unit an order, then press Execute or Enter. Eliminate the other
side to win. The turn label shows the result. Return with Scenarios.

Offline AI is off initially. Selecting a scenario clears the switch. Only
Default supports it. Campaigns, random maps, drills, multiplayer and Arena
keep their existing paths. Local matches skip API planning, retry and
post-game learning even with a configured key. This is synchronous Balanced (8 actions and 4 plans per side) handwritten
GameplayAI, with no promotion or strength claim. There is no turn cap.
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
  `commit()` in the shared button and keyboard execution path. Future timed
  planning should start on that signal and freeze the result in `commit()`.
  Planning completion only enables Execute.
- After animations and before the next plan, `turn_resolved(turn, state,
  actions, decision, outcome)` includes the final turn. The authoritative
  state and submitted actions can contain private information. Filter them
  before showing any diagnostic to the player. Nonmovement scene paths can
  include derived attack footprints. Normalize them to empty arrays when
  comparing with pure orders. A board edge can clip splash cells. In that
  case the controller checks a complete Rest set and records it with
  `fallback = "live_options"` without the rejected search scores. The decision contains the pre-turn observation.
