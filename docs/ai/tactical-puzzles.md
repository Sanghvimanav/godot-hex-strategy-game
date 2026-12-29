# One-turn tactical puzzles

From the imported Godot project, use a GameplayAI settings JSON object
(for example `{"own_max_plans":2,"opponent_max_plans":2}` for a synthetic
check). Supply a valid `proposal_checkpoint` descriptor to exercise a
proposal. Choose an unused private output path.

```sh
godot --headless res://tools/tactical_puzzles.tscn -- /private/settings.json /private/result.json
```

Each skill has two independent seat reports. The planner sees only its
projected history. Each selection faces a fixed scripted reply, identical
across planners. The report retains the actual proposal, orders, visible
enemies, casualties and outcomes. These midgames have fewer than six units
and cannot enter the reserved 3v3 opening pools. Keep all variants diagnostic.

`TacticalPuzzles.evaluate(world, side, orders, replies)` in
`tools/tactical_puzzles.gd` accepts complete teams and a nonempty array of
opposing teams. An empty report indicates invalid input. It enumerates all
own teams and ranks their worst outcome over the declared replies. A win
scores 1, a draw or unresolved turn scores 0 and a loss scores −1. The
outcome records distinguish draws from unfinished games. All tied orders
are retained. A missed defense means another order avoids defeat against
every listed reply. A forced loss requires a single legal reply defeating
every team. If different counters are required the report says
`no_safe_order`. Results apply only to this turn and these replies.

## Paired tactical facts

Use the same settings and output convention for the five Terran pairs.

```sh
godot --headless res://tools/tactical_pairs.tscn -- /private/settings.json /private/pairs.json
```

Each pair replays every legal team against the same complete Zerg rest
reply. Keep the entire suite together in the diagnostic pool. Movement
and energy share a positive case. Two isolated Marine definitions differ
only in access to the existing two-cell Dash. On a radius-one board a
charged dash interrupts the simultaneous hold by elimination. One point
short, staying on Command still draws. The Scout can defend with the same
shot at either distance. Switching its supporting flank forces the Marine
to switch targets. A sighting one or two turns old leaves the same urgent
Command defense on turn three.

`best_changed` means the sets of optimal orders are disjoint. Each
`best_outcome` shows the first tied team's result. `prediction_changed`
compares proposed teams and `score_changed` compares their total scores.
Both are null with proposals off. `orders_changed` compares the final
planner selections. `consequences_changed` compares their resolved
outcomes and casualties. The report includes the synthetic worlds for
offline replay. Only projected observations reach planning.
