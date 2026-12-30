# Hidden enemy memory for Coordinated search

The selectable handwritten Vanguard Sentinel profile extends Vanguard Coordinated with all three experimental settings and confirmed loss feedback. The original experiment left Arena defaults unchanged. [V1 Tactical](t22.md) subsequently made Sentinel the Arena Playtest default.

## Who owns each fact

* The simulator owns the world. A GameplayAI seat receives friendly units and the enemy units in friendly sight. Only these units can issue orders, deal damage or occupy an objective in search.
* The seat owns observation history for one match and faction. A visible enemy replaces every hypothesis for its ID. Once it disappears, its last observed hex seeds the next movement expansion. The tracker keeps a set of feasible hexes per ID. It never inserts guessed units into groups.
* A scenario may explicitly disclose deployment in the starting world's `public_enemies` dictionary, keyed by observing faction. Each entry is an array of enemy records containing `unit_id`, `def_path` and optionally `cell` as [q, r]. A known spawn seeds one hex. A known unit without a spawn can start on any unseen board hex. Unknown units stay unknown until seen. The map seed and unfiltered starting units never supply this information. Existing Arena scenarios do not declare opponent deployments.
* Each observation expands with legal movement geometry and staying still, then removes all currently visible empty possibilities. The first step respects observed energy and stun. Later steps use capabilities. Empty tracks expire. Supplied replay turns must be consecutive for complete negative evidence.
* Sentinel enables `confirmed_losses`. Match the Arena replay summary by intersecting the resolved deaths with enemies in the pre-turn view. A spotter may die during resolution. Remove confirmed IDs from both last sightings and hidden tracks. Never infer a death from disappearance. Committed turns update the seat, hypothetical search branches update only their local history. In private replay, each continuation uses its own resolved orders and casualties.

## How search uses uncertainty

Enable `hidden_memory` to collect the tracks. Alone it does not change scoring. Add either or both consumers.

1. `hidden_fire` checks how many feasible origins cover each action, including movement and passive timing. It discounts older information. A shooter contributes at most one worst target per origin. Staging can redirect exposed companion moves without changing the main pair.
2. `hidden_home` estimates the earliest arrival at friendly Command, then compares that deadline with the time one defender needs to reach a firing position. It can reserve a return plan. A visible holder switches the proposal to an immediate legal response. The deadline is optimistic, and the scoring weights are development heuristics.

Coverage fractions express geometric reach. They are not calibrated likelihoods of movement, survival or firing. The first-turn score is carried into depth refinement once because that comparison starts from a fresh evaluation. It does not simulate unseen orders or award real captures to possible occupants. A match reset, turn rewind or side change clears seat memory.

## Replay check

Run `res://tools/hidden_review.tscn` headlessly with one of `control`, `memory`, `fire`, `home`, `combined`, `sentinel` followed by private Terran trace paths after Godot's `--`. Keep output private. Check the final verification count and script errors. Compare fixed positions for decision attribution. In separate continuations, reuse recorded human orders only while legal and never score an incomplete game as a win.

## Deferred Phase 2 design · Using C0 with enemy tracks

The shared-policy comparison F ranks replies from visible actors only. Sentinel’s existing handwritten memory remains active. Extending neural prediction to hidden enemies is a separate proposal. It has no effect on the measured variants.

Use the [public enemy roster and enemy tracks](../../CONTEXT.md) as the boundary for inference. Before contact, infer a unit only if the rules explicitly disclosed it to that seat. If the roster gives a type but no cell, keep all feasible unseen locations. If it gives a spawn, start there and expand with elapsed turns. Without a roster or a prior sighting, leave the enemy unknown. Never infer a roster from the map seed, evaluation family, replay or opponent submission. The current comparison openings provide no public roster.

For example, a publicly listed Zergling with no disclosed spawn could be approaching either flank. A visible empty lane rules out its current presence in that lane. It does not establish a location on the other flank. After contact, update its track from the sighting. Clear disproved tracks and confirmed losses. Keep any estimate of a threat to Command separate from a real occupation, legal actor or guaranteed attack.

A future test should compare identical observation histories backed by different hidden worlds. At fixed search work the estimates and decisions must agree. Check roster absent, roster without spawn, disclosed spawn, lost sight, active stun, reacquisition, confirmed death and match reset. Measure early Command defense and false alarms separately by faction, keeping gameplay as the primary outcome. No change to public information rules or campaign activation is proposed.
