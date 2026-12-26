# Why pilot #140 submitted identical orders

**Neither flag replaced a candidate in 186 paired decisions.** The two
[supervised comparisons](research-pilot.md) never tested how ranking would
respond to a replacement. The replay found zero changes in ranked own
action lists, selected worst-case scores or submitted orders.

| Challenger flag | Faction | Decisions | Eligible | Replaced | Orders changed |
|---|---|---:|---:|---:|---:|
| Distinct threats | Terran | 51 | 0 | 0 | 0 |
| Distinct threats | Zerg | 51 | 0 | 0 | 0 |
| Joint edits | Terran | 42 | 2 | 0 | 0 |
| Joint edits | Zerg | 42 | 8 | 0 | 0 |

**Distinct threats.** The four-reply budget yielded fewer than four replies
20 times (6 Terran, 14 Zerg). Twice, both Terran, the source pool had no
extra replies. In the remaining 80 decisions (43 Terran, 37 Zerg) no attack
could be displaced. It had to threaten a relevant cell, leave every such
threat covered by another reply and make no objective progress. No new
reply became the worst response to a selected plan.

**Joint edits.** Of 84 decisions, 74 (40 Terran, 34 Zerg) lacked an
eligible second plan. The first plan is reserved and the second must exist,
make no objective progress and be free of counter-conditioning. Of the ten
eligible decisions, seven (2 Terran, 5 Zerg) had fewer than two units with
choices. The other three, all Zerg, produced no novel qualifying edit from
the adjacent pairs examined. No edited plan reached selection.

These are counts of decisions by the first blocking condition, not counts
of slots or individual attempts. Even an eligible slot does not guarantee
a legal replacement. Before another comparison, check that the proposed
mechanism actually changes candidates on representative development
positions at the intended budget. The two sets used different openings.
These observations establish no strength gain or equivalence.

## Reproduce offline

Use Godot 4.6 and a private copy of the four completed arms. From the
repository root, with the stopped pilot archive available locally, run

```sh
umask 077
copy=$(mktemp -d)
archive="$(git rev-parse --git-common-dir)/arena-evidence/v1.4a/pilot140/queue/artifacts"
cp -R "$archive"/exp-p140-control-* "$archive"/exp-p140-trial-* "$copy/"
cd hex-strategy-game
godot --headless --import
HOME="$copy" godot --headless res://tools/pilot_trace.tscn -- "$copy"
```

The [reader](../../hex-strategy-game/tools/pilot_trace.gd) checks all 64
receipt hashes against the [audit](pilot140/audit.json), excluding the
interruption drill. Each pair has identical recorded joint orders and
matching initial and final state hashes. Only the recorded orders advance
the replay. Separate GameplayAI instances retain challenger observation
memory across turns, using the archived control and trial settings with
`trace_replacements` enabled only for the trial.

All 372 reconstructed decisions matched their respective recorded orders,
simulation counts and selected worst-case scores (floating-point tolerance).
The pilot ran at `67cde3a`. The diagnostic used `3b2de5a` with local tracing
added. The gameplay source tree was unchanged between those revisions.
Candidate details are reconstructed, since the original receipts recorded
only the chosen actions and summary metrics. The tool emits aggregate
counts and exits nonzero on a missing receipt or replay mismatch. It
launches no games and needs no controller, queue journal or network.
Keep the temporary copy private and outside Git.

Verification on Godot 4.6 stable repeated the full replay after edits and
reproduced the table. The scene holds the same unit definitions as Arena
throughout the replay, so no separate resource warmup is needed. An empty
artifact directory failed with exit code 1 before reporting any counts.

## Inspect a decision locally

Set `trace_replacements = true` in settings for `GameplayAI.plan_turn` or
`GameplayAI.choose_actions`. Successful decisions include
`diagnostics.replacement_trace` even on a control with neither flag set.
Keep the raw trace private because it contains orders. Publish only aggregate
counts. Tracing uses existing search results and runs no extra simulations.

- `generated.own` counts the own source pool including counter plans.
  `generated.opponent` counts the reply pool. `considered` gives the two
  bounded widths after selection. `simulations_run` reports actual work.
- Each enabled flag has an event with `eligible`, `slot` (zero-based,
  -1 if unavailable), `replaced` and `reason`. A replacement also records
  `removed` and `added` orders. The slot precedes ranking. For joint edits,
  `selected` means the added plan was chosen. For distinct threats,
  `worst_ranks` lists rows where the new reply was worst among those
  examined and `worst_for_selected` tests the final choice.
- `ranked` lists own actions in search order with proposal, worst-case and
  average scores and worst reply actions. For `pruned` rows these evaluations
  cover only examined responses. `selected_rank` is the zero-based row
  chosen after exploration, `selected_actions` its orders and `selected_score`
  its worst-case evaluation.
