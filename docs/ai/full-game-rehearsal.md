# Independent evaluation rehearsal (#155)

The public suite `synthetic_duel_v1`, version 1, exercises the [confirmation contract](full-game-gate.md) locally. Run from the root with Python 3.11 and Godot 4.6 after project import.

```sh
export GODOT="$(command -v godot)"
"$GODOT" --headless --path hex-strategy-game --import
python3.11 -B -m unittest -v ml.tests.test_synthetic_confirmation \
  ml.tests.test_confirmation ml.tests.test_full_game_gate ml.tests.test_handwritten_arena
```

The [test](../../ml/tests/test_synthetic_confirmation.py) substitutes a dummy revision, machine attestation, registry, screen and owner. Only the in-memory fixture registry uses the sealed label required by preflight. It reads no real pool. The ledger and evidence live in a fresh temporary directory. The expected gate verdict is **blocked**. The adapter deliberately withholds external findings. Never register either fixture for confirmation.

[Godot](../../hex-strategy-game/tools/synthetic_confirmation.gd) accepts only identity or two public starts. A Marine faces a wounded Zergling one or four cells away, inside or outside sight. The seats have distinct private stores. Balanced and Fast swap factions and commit independently through GameplayAI. Each side must submit one legal action. The canonical simulator resolves one joint turn. Elimination takes precedence over the safety cap. Survivors at the cap remain unresolved.

The [adapter](../../hex-strategy-game/tools/synthetic_confirmation.py) rejects real revisions and other seeds. It reruns deterministic decisions and resolution in a fresh process and compares every field except elapsed times, including actions, settings and resulting states. Python separately reconstructs both openings and views including sighting memory. The runner verifies the first-state hash, swaps, effective settings, simulations, timings and terminal facts. The auditor checks complete assignments and compares archived evidence with in-memory digests before review. The replay shares the simulator and cannot detect a common rules defect. These digests protect against accidental drift within this test, without authenticating a producer.

Each Godot invocation has a hard process timeout. The pair and replay share the runner's remaining play time. Each process, including startup and four decisions, has at most five seconds. A timeout kills the process and leaves the claim consumed. Missing pairs fail the rehearsal audit. The [runner tests](../../ml/tests/test_confirmation.py) separately exercise partial reports with an external audit. This conservative process limit does not establish deployed interrupt behavior or measure strength.

## Proposed unfamiliar suite for independent review

Reserve `economy_transfer_v1` as a design proposal only. No generator, version or conditions have been approved. The 64 exposed development variants move three units and vary stockpiles on one radius-six terrain. They are related debugging cases. Exclude the entire family, transformed copies and all inspected, training, diagnostic, validation and human starts from confirmation.

1. Freeze equal shares of open central resources, separated flank deposits and asymmetric distant expansion. Independently generate terrain, resource placement and deployments per opening. Require reachable villages and crystal, legal unique starting cells, a viable extractor, production and combat units on each applicable side. Include both empty stores requiring extraction and immediate production from three people. Verify costs, extraction, spawn availability and legal responses against actual definitions. Reject duplicate geometry under rotation, reflection and relabeling. Keep swaps and repeats within each opening.
2. Propose elimination only, no command hexes, simultaneous elimination drawn, and a 60-turn cap after full joint resolution. Check elimination on turn 60 first. Count remaining games as unresolved. Verify compatibility with the intended game mode. Review the fixture and cap if competent validation opponents resolve under 80%. Any change requires fresh version review.
3. For future Expert comparisons freeze 5,000 ms per seat including observation and fallback. Use a monotonic deadline, stop cooperative planning, commit only the last complete legal plan or legal fallback, record interrupts and fail on overshoot. A separate process watchdog must enforce remaining run time. Verify early interruption and hidden-state invariance independently. The current fixed-work runner cannot certify these semantics.

## Independent review checklist

- Rebuild each installed opening independently and verify suite identity before opening access. Check the full registry, including retirements. Audit each seat's information, memory reset, legal orders, joint replay, resulting states and winner before binding findings to the frozen digest. Require separate evidence for unfamiliar improvement, tactical safety, specialist and league results, faction regressions and family deltas.
- Estimate variance on authorized validation only. For example, if opening-level resolved scores have SD 0.25 and resolution is roughly constant, a nominal 0.04 half-width suggests ceil((1.96 × 0.25 / 0.04)²) = 151 independent openings. Round to 153 for equal thirds. One mirrored pair each gives 306 games. At hypothetical 85% resolution expect about 260 resolved games. At 20 seconds per game allow 6,120 seconds plus startup, audit and timeout margin. This example exceeds a one-hour limit. Do not dispatch it. Check actual caps and decline infeasible plans.
- Before freezing, simulate the grouped gate on validation clusters with varying resolution, costs and expected effects. Check power for both 55% score and a lower endpoint strictly above 50%, plus the chance of missing 80% resolution. Retain caps and loss sensitivity. Repeats cannot replace independent maps. Fix sample, stopping rule and zero incremental cost before access.
- Require owner and independent evaluator review of benchmark version, exact conditions digest, revision, policies, qualified screen, runtime, resource limits and one-use claim. Keep persistent private custody for any separately authorized confirmation. No retries, release, default change or promotion follows from this rehearsal.
