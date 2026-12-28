# T21 full-game readiness at `220870e`

Historical snapshot. See the subsequent [sealed result](sealed-results.md) for current status.

**Keep [#127](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/127) open.** Two independent prerequisites are missing. The [T20 screen](t20.md) rejected Selective preview, and no installed suite implements the [private confirmation contract](full-game-gate.md). [PR #144](https://github.com/Sanghvimanav/godot-hex-strategy-game/pull/144) passed its headless and Python checks. Neither check establishes full-game readiness. This investigation ran no games, inspected no sealed or human examples and made no promotion decision.

## What can run today

| Path | Capability and boundary |
| --- | --- |
| [Arena v4](../../hex-strategy-game/src/simulation/pure_state_arena_suite.gd) | The `full` preset expands coverage to 32 mirrored openings with optional extra variation. All presets draw on eight self-play families, `compact_v1` or `legacy_v1`, and family limits plus two turns (10–17 total). More seeds or another profile name cannot establish full-game transfer. |
| [Godot Arena](../../hex-strategy-game/tools/ai_arena.gd) | `--local-plan` builds validation jobs with per-seat timings and optional states. The manifest lacks the required benchmark identity. Only the research-side path checks replay and emits a start hash. It selects one seat assignment, loads trial code and hashes the job state with PureStateHash. Confirmation requires both assignments and a different digest over the first recorded state. |
| [Offline play and Arena Playtest](offline-match.md) | Offline AI supports Default only, with elimination, no cap and interruptible planning (Normal 500 ms). Playtest uses fast Arena openings with command hexes and a cap. Both involve a player. Selecting Expert does not produce a controlled AI comparison. |
| [PureStateGameRollout](../../hex-strategy-game/src/simulation/pure_state_game_rollout.gd) | Reusable engine for two GameplayAI seats with separate sighting memory, joint resolution, timing, state recording and order replay. It ensures command hexes even when absent. It times synchronous planning without interrupting it at the decision limit. |
| [confirmation.run](../../hex-strategy-game/tools/confirmation.py) | Checks owner inputs, qualified screen, installed identity and runtime before an irreversible claim. Verifies pairs and reports through the gate. Requires external `inspect()`, `play(...)` and `audit(rows)`. Its [settings checks](../../hex-strategy-game/tools/handwritten_arena.py) support handwritten search here, even though the gate also describes evaluator-only comparisons. |

## Decisions before implementation

1. **Owner and independent evaluator** choose the intended victory rules and representative scope, including which objective, economy and production situations should transfer. [Scenarios](../../hex-strategy-game/src/global/scenarios.gd) includes `zerg_vs_terran_v2` with a base, excavator, Fester and resource tiles. It is a useful conversion fixture only. Running it through the rollout adds objectives. Elimination-only play would require separate review of both rollout and adjudication compatibility.
2. **Owner** approves a versioned generator, map profile, supported rules, initialization, caps and timing semantics after development validation. Decide how measured synchronous decisions represent the deployed planner. Preserve the [gate](full-game-gate.md) and existing evidence. Any evaluation change needs fresh version approval.
3. **Independent evaluator and owner** separately review the candidate screen, evidence sources, audit responsibilities and resource plan. Before any claim, freeze the exact revision, policies, device, worker, decision budget, ordered independent openings, repeats, game and seconds caps and zero incremental cost. Derive sample size from validation variance. Obtain external approval of version, conditions digest, suite identity, screen and unique claim. This document authorizes no dispatch.

## Smallest staged verification path

Use development fixtures first. Keep all benchmark changes under independent review. Test paths below are relative to [Godot tests](../../hex-strategy-game/tests/) and [Python tests](../../ml/tests/).

| Stage | Existing fixtures | Evidence still needed |
| --- | --- | --- |
| 1. Opening and rules | `test_pure_state_arena.gd`, `test_turn_execution_core.gd`, `test_pure_state_command_hex_rules.gd` | Rebuild approved openings independently. Check unit definitions, resources, extraction, spawning, objectives and cap. Verify identical starts across swaps and repeats. Reject aliases that disguise duplicate openings. Validate resolution with competent opponents on development or validation maps before freezing. |
| 2. Local pair adapter | `test_pure_state_game_rollout.gd`, `test_handwritten_arena.py`, `test_confirmation.py` | Inspect installed suite without receiving openings. Exercise one synthetic pair through the real adapter outside the sealed workflow. Record states, hash the serialized first `state_before` per contract, compare to independent initialization and enforce the remaining process timeout. Reject drift, missing timings, swapped identities and changed caps. |
| 3. Independent audit | `test_gameplay_ai.gd`, `test_pure_state_legal_actions.gd`, `test_full_game_gate.py` | Check hidden-state invariance, reconstruct each seat’s observations and validate orders. Replay every turn and compare resulting states and terminal facts. With [command rules](../../hex-strategy-game/src/simulation/pure_state_command_hex_rules.gd), the same living unit must occupy the enemy command hex at turn start and end. Simultaneous captures draw, then elimination takes precedence over a single capture. A cap alone stays unresolved. |

The Python verifier checks reported counts and capture flags without simulating the orders. The audit callback receives summary rows, so the auditor needs independent access to the private pair folders and screen evidence. Match by seed, repeat and faction since game IDs recur across repeats. Bind fair information, legality, unfamiliar improvement, critical failures, league weaknesses and family and faction findings to the audited digest. Never infer them from wins.

Only a separately authorized confirmation may use the persistent private ledger. A crash or timeout consumes the claim. Preserve partial evidence and the stop reason without retrying. Report grouped confidence, score, resolution, caps, loss sensitivity, timings and regressions per [the review procedure](full-game-gate.md). Keep private identifiers out of public reports and leave the champion unchanged pending human review.
