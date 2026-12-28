# One turn result for live play and replay

**Status** — Approved design for implementation. The six milestones below describe target behavior. The reference baseline is [PR #165](https://github.com/Sanghvimanav/godot-hex-strategy-game/pull/165) at `92b4df3`.

For each played turn, the match resolves the exact accepted orders once. It commits the result before animation begins. Live play and ordinary replay show the same facts to the same player, even if animation timing, scene positions or playback speed differ.

Use the [shared glossary](../CONTEXT.md#turn-resolution) for terminology. The [resolution decision](adr/0024-resolve-each-played-turn-once.md) distinguishes played turns from hypothetical search and independent verification.

## Ownership and execution order

| Owner | Responsibility |
| --- | --- |
| Local match or multiplayer server | Initialize from scenario and configuration, allocate stable unit IDs, own state across turns, validate and lock orders, commit state and history. |
| `TurnExecutionCore` | Resolve movement, targeting, hits, healing, self-damage, energy, effects, resources, spawning and death. Record facts at the point they become known. |
| Configured match rules | Adjudicate elimination, command hex capture, victory, draws and turn limits once from the resolved position. Preserve the difference between a draw and an unresolved turn cap. |
| Arena | Supply match configuration and retain exact submissions, capture progress, outcomes and AI diagnostics, including preview play. |
| Player view preparation | Determine what one observer may see at each event and checkpoint. Prepare filtered snapshots, events and summary data. |
| `TurnPlayback` and board | Collect draft orders on the board. Animate the supplied player view, present summaries and restore or reconcile the display. |

Follow [match ownership](adr/0028-match-owns-game-state.md) and [atomic commitment](adr/0029-commit-turns-atomically.md).

1. Initialize visual and headless play through the same scenario rules, including overrides, resources, effects and objectives. Assign IDs before rendering and preserve them through spawning, death, restoration and serialization. Never use a scene instance ID as a match identity.
2. Freeze the planning position and exact accepted orders. Keep AI decision metadata separate from submitted orders. Preserve the existing planner entry point and fair information limits from [ADR 0021](adr/0021-shared-local-planning.md) and [ADR 0019](adr/0019-training-only-privileged-information.md).
3. Resolve on isolated working state. Apply match rules once. Validate the result, including identity, phase order, final state and outcome. Commit the state, turn progression, terminal status and history together. Publish only after success.
4. On failure, discard partial changes and report the error. Keep the previous state, history and turn number intact. Preserve accepted orders and block further progression until recovery. Never emit a partial result or ask the scene to finish resolution.
5. Prepare each authorized player view and play it. A playback or delivery failure cannot undo a successful commit. A later action, effect or animation callback cannot mutate the committed position.

## Result contract

Use typed GDScript values for played turns and explicit versioned dictionaries for storage and transport. The following names describe required data. Keep existing pure-state dictionaries for simulation. See [ADR 0026](adr/0026-record-phase-changes-between-board-snapshots.md).

| Record | Required content |
| --- | --- |
| Turn result | Schema version, match and instance IDs, resolved turn number, starting state, exact orders by side, ordered phase results, authoritative final state, capture progress and match outcome. Distinguish the resolved turn from the next planning turn. |
| Phase result | Phase name, executed actions, cancellations with reasons, hits, healing, effects and changes to units, group inventories and tiles. Represent empty checkpoints even when playback skips them. |
| Action | Stable actor ID, action key, link to submitted order or passive trigger, resolved origin, destination, path and affected cells as applicable. Distinguish a miss or ineffective heal from a cancellation. |
| Hit or heal | Link to action or effect, source when applicable, target ID, affected cell, kind and amount before combined HP limits. Identify self-damage explicitly. |
| Unit change | Stable ID, absolute before and after values for changed fields, including cell, HP, energy and effects. Include starting and ending HP for affected units even when equal. Represent creation and removal explicitly with enough unit data to reconstruct either side. |
| Player view | Observer-authorized starting and ending positions, observable phase facts, visibility transitions and outcome. Keep sufficient information to restore a unit entering sight without exposing its hidden history. |

Preserve stable numeric identities across JSON round trips, including numeric dictionary keys. Validate versions and required fields on decode. Exclude nodes, callbacks and scene references. Preserve deterministic order for display and serialization without assigning combat priority to that order.

### Phase semantics

Run **Fast Move → Fast Ability → Move → Ability → Slow Move → Slow Ability → Spawn → End of turn**. The last checkpoint records ongoing effect ticks and expiry after the seven existing action phases. Preserve existing effect activation timing. Apply command capture and outcome rules after the resolved position is available.

- Collect simultaneous changes before applying HP limits once per phase. Record each contribution independently of the resulting HP loss. A unit alive at the start of an ability phase can complete its action even if it dies in that phase. Cancel later orders with the recorded reason.
- Record executed orders that hit nothing or heal a full-health target. Include triggered passives and omit unsuccessful automatic checks. Never infer a passive trigger from scene geometry.
- A 2 HP unit taking two hits of 2 ends at 0 HP. Record both hits, 4 incoming damage and 2 HP lost, without naming a killing blow. At 1 HP, taking 1 damage and receiving 1 healing in the same phase leaves 1 HP without a death event.
- Reapplying the recorded changes from the opening position must reproduce the resolved position, including spawned units and removed units. Account for match-rule changes and turn advancement when comparing with the final state.

### History and simulation

Keep the most recent eight detailed player views for visual replay. Preserve compact full-match history for authorized analysis, including exact orders and Arena diagnostics. Avoid duplicating detailed snapshots across histories. Keep hidden facts out of player-facing history and opponent planning inputs.

Search may omit detailed recording and must allocate no presentation objects or detailed playback records. Identical inputs must yield identical gameplay results in either mode. Keep `PureStateReplayV1` independent. It re-resolves recorded orders and checks state hashes without consuming animation output.

## Visibility and playback

Apply [player visibility](adr/0025-preserve-player-visibility-in-replay.md) before transmission, animation, summaries and visual history. Use event-time sight from resolved positions, including visible path segments and changes at phase boundaries. Never use just the opening or ending visibility set.

- Clip movement at the sight boundary. Hide unseen endpoints and later unseen deaths. A later sighting cannot reveal earlier hidden events. Distinguish leaving sight from dying.
- Show a visible victim reacting to an unseen hit. Omit identifying IDs, origin, trajectory, directional sound, camera movement and hidden action details. Use a neutral description such as “Marine took 1 damage from an unseen source.”
- Give host and remote clients the same protections. Keep full results internal to authorized match operations and verification. Omniscient replay requires separate authorization.

Use [one playback engine](adr/0027-share-live-and-replay-playback.md). For each observable phase, highlight the phase, animate independent actions concurrently and wait for participants to finish. Apply the combined outcome once, display damage, healing and deaths, refresh visibility, then advance. Show separate aggregated damage and healing numbers per unit, using recorded HP for the bar. Reveal observable contributions progressively and keep the completed summary available for inspection.

| Exit or interruption | Required behavior |
| --- | --- |
| Live completion or skip | Reconcile all displayed units, effects, resources, objectives and visibility to the authorized final position. Start planning only if play continues. |
| Replay completion or skip | Restore the exact board, visibility, unfinished orders, selection and planning or terminal state from entry. Remove temporary units. Leave match history and turn progression untouched. |
| Missing actor, failed animation or divergent display | Invalidate pending callbacks, log the discrepancy without private data and reconstruct from the nearest safe recorded checkpoint. If continuation is unsafe, take the appropriate exit above. Never rerun combat. |
| Phase navigation or restart | Invalidate previous animation work. Rebuild from the filtered opening state and recorded changes through the chosen checkpoint. Rebuild the summary to the same point. |

### Playback controls

The summary panel offers **Skip** and a speed button that cycles through 1×, 2×, 4× and 0.5× in live play and replay. Replay also offers the following controls.

- **Pause** freezes playback. **Resume** continues at the selected speed.
- **Previous** and **Next** pause at the adjacent phase boundary. During an animation they show the opening or outcome of that phase. You can step through empty phases. At the opening, Previous is disabled. At End of turn, Next is disabled and Resume finishes the replay.
- **Restart** returns to the opening, preserving speed and pause. Stepping and restarting cancel pending animations and rebuild the board, visibility and summary from the recorded player view.
- **Skip** exits even while paused. Finishing or skipping returns to the original planning or game-over screen.

## Multiplayer lifecycle

Bind messages to the match, match instance and turn. Bind submissions to the authenticated player and assigned side as well. The server accepts one valid choice per player per turn. Acknowledge an identical retry without replacing orders or executing again, including after a lost acknowledgement. Reject conflicting retries, stale submissions and messages for previous instances. A retry acknowledgement never makes an old choice valid for a new turn.

| State | Permitted interactions and transitions |
| --- | --- |
| Planning | Edit orders, inspect replay or submit. Block submission during replay. Preserve the draft on submission. |
| Submitting | Disable edits, replay and repeated submission. Rejection restores planning with the draft intact. Acceptance locks the orders. |
| Waiting for opponents | Allow neither editing nor replay. Show readiness without exposing choices. A valid result can advance directly from submitting if it arrives with acceptance. |
| Playing resolved turn | Serialize playback. Queue dependent notifications, including game over. Skip and completion take the same exit. |
| Game over | The server closes submissions when the terminal result commits. Show the outcome after playback. Allow replay inspection and return to the terminal screen. Restart creates a new match instance. |

Ignore duplicate results, including the one currently playing. Discard stale results. On a gap, suspend progression and request the latest authorized snapshot for the same instance. Invalidate stale presentation work before applying it. Resume from the confirmed state without inventing missing animations. A disconnect stops playback safely, blocks interaction and shows the interruption. Seat recovery, timeouts, forfeits and reconnection are separate work.

For older result payloads, retain supported movement timing and safe legacy summaries where the supplied evidence permits. Use the authorized server state for reconciliation. If a fact or its visibility cannot be established, omit it. If no safe state is available, request one. Never fall back to scene combat. Compatibility with older results does not permit unscoped submissions or unfiltered broadcasts.

## Implementation sequence and exit criteria

Keep the game playable after every milestone. Retain the current presentation until its replacement works. Use the current resolver as the gameplay baseline. Investigate every unexplained gameplay difference and block migration until corrected or explicitly approved as a rule change.

| Milestone | Work and exit criteria |
| --- | --- |
| 1 · Authoritative records | Add failing behavioral tests first. Extend [the core](../hex-strategy-game/src/battle/turn_execution_core.gd) at hit collection, phase application and effect ticking. Prove reconstruction, serialization and recording-disabled parity. Keep new full records off the existing broadcast path. |
| 2 · Match ownership | Unify initialization and commitment in [offline play](../hex-strategy-game/src/battle/offline_match.gd), [Arena](../hex-strategy-game/src/battle/arena_playtest_controller.gd) and [simulation](../hex-strategy-game/src/simulation/pure_state_simulator.gd). Replace Arena’s second simulation in normal and preview play. Migrate planning and mistake review away from scene-derived state. Prove one commit and one adjudication, including failure rollback. |
| 3 · Shared playback | Replace local live and replay combat in [the board](../hex-strategy-game/src/battle/nodes/units/units.gd) with filtered views and TurnPlayback. Remove duplicate effect ticks. Deliver concurrent animations, progressive summaries, damage and healing totals, skip, restoration and recovery. Verify the actual board under timing and position mismatches. |
| 4 · Multiplayer integration | Update [the server](../hex-strategy-game/src/server/game_server.gd), [server executor](../hex-strategy-game/src/server/server_turn_executor.gd) and [battle client](../hex-strategy-game/src/battle/battle.gd). Implement the lifecycle, filtered result delivery, reconciliation and legacy fallback. Verify host and remote behavior. Retire [TurnExecutor](../hex-strategy-game/src/battle/turn_executor.gd) after migration. |
| 5 · Multiplayer privacy | Replace existing full-state and pending-order broadcasts with per-recipient state and readiness. Audit initial state, refresh, restart, resync and host delivery. Verify actual serialized messages. New turn records must already be filtered when first transmitted in milestone 4. |
| 6 · Playback controls | Add speed, pause, phase navigation and replay restart as specified above. Prove every exit converges on the same authorized state, including repeated seeks and skips. |

Before removing helpers, check scripts, scenes, signal connections and dynamic calls for `_record_turn_before_execution`, `_run_planned_actions_phase3`, `_collect_actions` and `execute_turn_spec`. Migrate remaining callers and useful tests. Keep shared geometry needed by rules or planning. Remove scene-side victim selection, passive hit tests, damage bookkeeping and redundant execution paths. Update source links when files move or disappear.

**Extension rule.** Every new ability defines its effects in the resolver, exposes the facts needed for player views and tests live and replay behavior. Presentation may choose visuals and timing. It may never determine a gameplay consequence.

## Verification and definition of done

Use synthetic fixtures through public entry points and actual animation completion signals. Preserve [#165](https://github.com/Sanghvimanav/godot-hex-strategy-game/pull/165) regressions. Replace tests of deleted helpers with equivalent behavioral checks. Update the old summary auto-close expectation to reflect continued access after playback.

| Exercise | Required evidence |
| --- | --- |
| Fast Move into passive contact, then a later order | Stable IDs, cells, origin, hit, HP and death agree at each phase. A dead unit’s later action is cancelled. |
| Mutual kills, overkill, simultaneous healing, clamping, misses and ineffective heals | Recorded contributions and displayed totals agree. No temporary death, fabricated hit or arbitrary killer. |
| Spawn costs, self-damage, energy, extraction, ongoing effects and expiry | Apply once. Reconstructed state and independent ReplayV1 hashes agree with the expected boundaries. |
| Wrong scene positions, reversed animation completion, skipped or failed playback | The same victims and HP appear in live play and replay. Final reconciliation and restoration succeed even after delayed callbacks fire. |
| Replay with unfinished plans or after game over | Orders, selection, board, visibility and previous lifecycle state survive. Eight-turn retention and compact analysis history both work. |
| Hidden source, partial movement, later sighting and unseen death | Compare views and serialized payloads for two positions differing only in unobservable facts. No hidden details appear in history, animation or feedback. |
| Arena, preview, offline and server play | Count one authoritative resolution per committed turn. Verify exact orders, diagnostics, capture, victory, draws and caps. Inject a failure after movement and verify unchanged state and history. |
| JSON round trip, old payload and unavailable facts | Preserve numeric IDs and supported movement phases. No invented outcomes or unauthorized disclosure. |
| Duplicate, conflicting, late and missing messages, disconnect and restart | No double commit, overlapping playback, accidental next-turn order or stale restoration. Verify safe resync and immediate terminal lock with delayed victory presentation. |

Start with the Godot suites for `turn_execution_core`, `turn_executor`, `unified_pipeline`, `replay_restore`, `server_turn_executor`, `pure_state_replay_v1` and `arena_playtest`. Follow the [AI checks guide](ai/checks.md) from the repository root with Godot 4.6 and Python 3.11. The standard test command imports the project before running Godot and Python checks.

```sh
scripts/ai doctor
scripts/ai test
bash hex-strategy-game/tests/run_offline_match.sh
bash hex-strategy-game/tests/run_preview.sh
bash hex-strategy-game/tests/run_mistake_review.sh
```

Run `scripts/ai test --integration` on the committed candidate because its mirrored fixture uses committed HEAD. If the original private six-turn reproduction is available, verify both recorded playback and fresh resolution against its known outcomes. Report an unavailable fixture as skipped. Keep private traces, recordings, helpers and logs out of the repository.

Benchmark the baseline and candidate locally with identical fixed synthetic positions and orders. Warm up both builds, repeat measurements under the same conditions and report time per resolution and relative change. Investigate repeatable slowdowns above 5% with recording disabled. Verify that detailed recording changes neither outcomes nor search behavior. Keep evaluator changes, search strategy, training, measured campaigns, promotion and balance outside this migration.

The migration is complete when all six milestones meet their exit criteria, the verification matrix and performance checks pass, the private reproduction passes if available, obsolete paths are removed and the documentation matches the shipped interfaces. Record test results, performance comparisons and any fixture skips with the implementation review.
