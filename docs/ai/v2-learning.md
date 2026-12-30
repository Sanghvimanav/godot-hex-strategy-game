# V2 Learning

Build a tactical opponent that learns from play, transfers what it learns to unfamiliar armies and recovers quickly after a balance change. Stop routine strength training when it beats the creator outright in more than 75% of a complete test series.

[Published specification #103](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/103) · [Roadmap](../../AI_ROADMAP.md) · [Why learning comes first](../adr/0025-learn-before-expanding-tactical-play.md) · [Glossary](../../CONTEXT.md) · [Later milestones](implementation-plan.md#beyond-v2)

## Tactical scope

Use three to five units per side drawn from Marine, Scout, Excavator, Zergling, Hydralisk and Shardling. Preserve combat, visibility, elimination and Command capture. Vary maps, formations and compositions without resources, buildings, spawning or new units. Seek surprising winning strategies while the creator actively tries to exploit the opponent. Adaptation to individual players is outside V2.

## Engineering checkpoints

Review the evidence at each checkpoint. These are internal milestones. A failed hypothesis can change the next experiment. Promotion and public release remain separate owner decisions.

| Checkpoint | Work | Evidence for review | Tickets |
|---|---|---|---|
| [V2.0](https://github.com/Sanghvimanav/godot-hex-strategy-game/milestone/6) · Baseline | Generate fresh 3v3 formations with the V1 roster. Freeze released Sentinel as the primary development baseline and retain Balanced as benchmark champion. Record both configurations and separate training and evaluation families. | Replay reproduces legal observations and results. Report baseline strength, games and usable examples per worker-hour, caps, failures and cost. | [#204](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/204), [#205](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/205), [#206](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/206) |
| [V2.1](https://github.com/Sanghvimanav/godot-hex-strategy-game/milestone/7) · Learning cycle | Run search-guided self-play, train coordinated proposals and use them in the shared planner. Start the dashboard and make compatible retained checkpoints playable. | Trace a decision from training data through a checkpoint to a played game. Compare choices and outcomes with learning disabled. Explain a negative result if the cycle produces one. | [#207](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/207), [#208](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/208), [#209](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/209), [#210](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/210), [#211](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/211) |
| [V2.2](https://github.com/Sanghvimanav/godot-hex-strategy-game/milestone/8) · Improvement | Freeze the challenger and test on unfamiliar paired 3v3 starts. | Meet the [V2.2 strength target](#strength-comparison) against Sentinel. Report uncertainty, faction splits, regressions and repeatable counters. | [#212](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/212) |
| [V2.3](https://github.com/Sanghvimanav/godot-hex-strategy-game/milestone/9) · League | Add diverse opposition and automatically generate practice cases for recurring failures. | Show whether targeted practice improves unfamiliar variants while retaining earlier skills. | [#213](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/213) |
| [V2.4](https://github.com/Sanghvimanav/godot-hex-strategy-game/milestone/10) · Transfer | Vary 3v3 compositions, then add 4v4 and 5v5, unequal forces, damaged units and midgame starts. | Measure frozen performance by size and composition before further training. Recheck prior stages as the curriculum expands. | [#214](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/214) |
| [V2.5](https://github.com/Sanghvimanav/godot-hex-strategy-game/milestone/11) · Recovery | Change a unit stat in an isolated rules version. Measure immediate play and time to recover. | Report the full learning curve, elapsed time, games, compute and strength against fixed opponents under the changed rules. | [#215](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/215) |
| [V2.6](https://github.com/Sanghvimanav/godot-hex-strategy-game/milestone/12) · Creator | Test one frozen opponent in at least 20 unfamiliar games across both factions. | Apply the [creator stopping rule](#creator-test). Record failed counters and preserve the tested checkpoint. | [#216](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/216) |

Run training infrastructure and AI development in parallel where dependencies permit. Integrate at playable checkpoints. Separate engineering deliverables from experimental hypotheses and review results before expanding scope.

## Phase 1 experiments

The [updated roadmap](../../AI_ROADMAP.md#v22a-priority--demonstrate-self-improvement) sets the research order. Retain the V2.2 strength target as a separate decision. Freeze settings, budgets, data and hypotheses before each run. Exploratory accuracy alone cannot qualify a checkpoint.

| Test | Comparison | Decision |
| --- | --- | --- |
| E01 | Fit 32 nonempty teacher decisions with C0. Measure conditional actor accuracy and cross-entropy. | Check that the network can memorize at least 95% of targets. Investigate failures before scaling. |
| E02 | Match initialization and training batches across longer SGD and AdamW fits. Include the three-update reference. | Check convergence and held-out opening loss. |
| E03 | Compare fixed coordinates with six rotations at equal updates. Keep actions, paths and effects aligned. | Check generalization on original and rotated held-out openings. Keep every transformation with its source. |
| E04 | Grow from 178 to 1,000, 5,000 and 20,000 distinct decisions as throughput permits. | Compare learning curves, faction results and cost. Never count rotations or duplicate rows as new experience. |
| E05 | Compare no proposal, last-slot replacement and alternative insertion with identical replies, width and time limits. | Measure displaced winning plans, final orders, caps and paired scores, including interception and repetition diagnostics. |

**Human demonstration comparison.** Compare the same training schedule with and without private human decisions. The owner designated existing non-tutorial Arena playtests for learning, superseding the original development-only designation for this generation. Preserve the historical records. Exclude tutorial, independent tests and incompatible examples. Project pre-turn observations through GameplayAI and require legal human orders. Keep opponent orders and outcomes out of policy inputs. Record source hashes, rejections and repeated openings privately. Retire whole demonstration families including faction swaps and rotations from evaluation. Use fresh starts for creator tests. Add future explicitly designated practice sessions in a new frozen manifest, never mid-run.

### Phase 1 findings

[C0 passed the memorization check](phase1-e01.md). [E04-C](phase1-e04c.md) established the [C0 learning recipe](learning-plan.md) and extended the [optimizer](phase1-e02.md) and [dataset](phase1-e04b.md) comparisons. On 1,000 decisions, SGD at 1,000 updates improved held loss and hits over 200 updates for all five initializations. AdamW reached both thresholds sooner. Retain the 200-update control for play. The longer fit scored 56.25% across 20 opening pairs, with a 95% interval of 45.0–67.5%. [Rotations](phase1-e03.md) helped across frames but reduced original-frame accuracy. The [audited practice data](phase1-human-import.md) improved [teacher imitation in the mixed fit](phase1-human-fit.md). Both results need more than two development openings for confirmation. [Protecting an interception](phase1-e05.md) fixed the scripted case without changing either repeated game. Playing strength and promotion remain separate decisions.

## Phase 2 findings

[Policy plus value scored 54.2%](phase2-results.md) against the retained policy alone across six development pairs. The interval included parity and neither arm faced a Command rush by turn five. The separate opponent-order audit found no reduction in missed dangers.

The [frozen C0 comparison](c0-abcd-results.md) tested 1,000 updates against the 200-update control. Adding logistic value raised the observed score from 50.0% to 66.7%, but the gain disappeared when one Midfield opening was omitted. Neural value scored 45.8% with either reply method. Learned replies gained 25 points as Zerg and lost 25 as Terran. Review these findings with the owner before activating Phase 3.

## V2.1 review before V2.2

**The retained proposal changed 42 of 143 team decisions** against a Sentinel search on the same observation at `4cbb263`. The third epoch (digest prefix `da9554aa`) changed the candidate set 97 times. In 29 of the 42 changed decisions the search selected the learned plan. The other 13 changed indirectly. For example, on opening 20301, Terran turn 3, the proposal displaced a candidate and search changed one unit’s order without selecting the proposed team.

| Challenger faction | Wins | Draws | Losses | Match score |
|---|---:|---:|---:|---:|
| Terran | 3 | 2 | 1 | 66.7% |
| Zerg | 4 | 0 | 2 | 66.7% |

All 12 games ended by Command capture, including two simultaneous captures. No games hit the cap or failed. The 95th percentile decision time was 1,028 ms with the checkpoint, 1,023 ms for the matched offline Sentinel search and 1,120 ms for the live Sentinel opponent. Concurrent tests may have affected timing. These measurements cannot isolate inference overhead.

[Calibration](tactical-calibration.md#first-local-calibration), [training](tactical-training.md#first-local-training-generation) and [comparison](proposal-comparison.md) charged 947 worker seconds and USD 0 incremental cost. Each of the 178 distinct training examples appeared twice. Six validation openings leave substantial uncertainty about strength. Keep Sentinel as the default and use fresh paired openings for the separate V2.2 strength test. No promotion follows from this pilot.

The [Experiment record](v2-pilot/records/exp-v2-comparison-4cbb263.json) and [evidence manifest](v2-pilot/evidence/exp-v2-comparison-4cbb263.json) preserve the frozen conditions, timing and decision counts.

## Strength comparison

For V2.2, require at least 55% match score against frozen Sentinel on unfamiliar openings at equal thinking budgets, with the lower end of the two-sided 95% interval above 50%. Predeclare the sample and budget. Group faction swaps and repeats by opening. Report each faction, caps and sensitivity to scoring caps as losses. Require no new critical tactical failures. Insufficient evidence is inconclusive. Track Balanced separately for continuity. The [formal promotion gate](../../AI_ROADMAP.md#promotion-gates) still applies independently.

## First learning cycle

1. Reserve distinct opening families for training and validation. Keep the [six public formations](tactical-six.md) diagnostic. The [12-game timing](tactical-six-results.md#timing-and-verification) measured Sentinel versus Balanced. Measure self-play and end-to-end training separately.
2. Verify that the player’s observation and action record reconstruct the model inputs without hidden orders. Extend the [training export](training-export.md) with supervision for coordinated proposals. Terminal outcome labels alone do not identify which plans search preferred.
3. Generate fresh self-play games for each generation. Compare epochs on the same data within a generation. Record parent checkpoints, rules, seeds, training sources and costs. Retain validated improvements and their lineage.
4. Hold the evaluator, reply logic and thinking budget fixed while changing plan proposals. Record which candidate plans and selected orders changed. Investigate unchanged choices before interpreting a score difference.
5. Compare complete games on matched starts with factions swapped. Report match score, unresolved games, Command and elimination outcomes, timing and uncertainty by opening. Keep validation, sealed promotion and independent human evidence separate under the [evaluation policy](../adr/0022-sealed-promotion-evaluation.md).

## Training and evaluation

**Hybrid learning.** Combine simulator search, existing play, eligible demonstrations and fresh self-play. Let outcomes challenge the teacher’s recommendations. Later compare learning from scratch to measure dependence on prior guidance. Keep the [teacher’s privileged inputs](../adr/0019-training-only-privileged-information.md) out of gameplay.

**What to learn.** Prioritize proposing coordinated plans and predicting opposing replies. Also learn to estimate position value and allocate search effort. Test each contribution separately at equal turn budgets. Check whether choices change and whether they improve full-game results. Use final outcomes as the primary objective. Remove intermediate rewards that discourage winning sacrifices.

**Opponents and practice.** Include the strongest current agent, earlier generations, Sentinel, Balanced, aggressive and defensive specialists, Command rushers and trained exploiters. Keep independent evaluation opponents separate. Automatically generate practice variations for recurring weaknesses, mix them with ordinary games and check transfer on unfamiliar variations. Retest earlier skills to detect forgetting.

**Human games.** Train only on explicitly designated demonstrations. A diagnostic game can suggest a general weakness such as split attacks against Command. Generate independent starts from that idea without copying positions, orders or traces. Keep diagnostic games and creator tests out of training.

## Learning architecture

**Shared model.** Use [one model across factions](../adr/0026-learn-from-unit-capabilities.md) with observations from the acting player’s perspective. Compare results for each faction separately.

**What the planner knows.** Supply legally observable mechanics and unit attributes, including movement, attack range, damage, health, energy, ability effects and costs, visibility and Command capture conditions. Test transfer both with and without supplementary unit identity. A range change must reach the planner through the rules even before retraining.

**Coordinated proposals.** Give every legal action a path into learned plan generation before pruning. During training, explore alternatives that handwritten tactics would discard. Revise earlier orders as the team plan develops and score the complete combination. Check whether a winning coordinated plan survives selection. A bounded search need not simulate every combination.

**What the planner chooses.** Offer focus fire, retreat, flanking, sacrifices and Command defense as optional proposals. Let the planner combine or reject them. Use learned predictions to focus live simulation on promising plans and dangerous replies. Compare strength at equal compute and compute needed for equal strength. If an unconventional legal strategy dominates, keep it available and report the replay and tested counters for balance review.

**Simultaneous decisions.** Predict likely opposing orders and also simulate dangerous counters. Where predictable play is exploitable, test [strategic mixtures](../adr/0017-replayable-mixed-strategies.md) against deterministic choices. Record the seed, completed work and chosen orders for replay. Disable training exploration during evaluation.

**Fair play.** Compare training with and without a [privileged teacher](../adr/0019-training-only-privileged-information.md). In automated tests, hold the player’s observation, search work and seed fixed while changing hidden state or unseen orders. The deployed opponent must produce the same decision.

**Performance and comparison.** Start with search-guided self-play. Compare alternatives under the same benchmark when evidence warrants it. Track playing strength, elapsed time and games to learn, transfer to unfamiliar games and compute cost. Profile Godot simulation and measure games per worker-hour separately from end-to-end training time. Optimize measured bottlenecks first. Require agreement with the authoritative simulator before adopting native acceleration.

## Recovery test

The planner should use changed legal actions and their simulated consequences immediately. For example, after a range increase, test whether it considers shots at the new distance before training. Measure zero-shot strength in full games separately. Target recovery within two hours for routine balance tweaks and overnight for substantial changes within the tactical scope. Recovery means reaching at least the pre-change match score minus five percentage points against a fixed reference league. For an 80% baseline the target is 75%. Record whether the frozen opponent already meets the target under the changed rules. Compare it with the retrained opponent on matched unfamiliar starts under those same rules, swapping factions at equal turn budgets. Report results by faction and flag possible balance shifts separately.

## Creator test

Play at least 20 games on unfamiliar starts, covering both factions. Give the AI at most five seconds per turn and no access to submitted enemy orders. Encourage the creator to exploit predictable play throughout. Stop routine strength training when the [AI win rate against the creator](../../CONTEXT.md) exceeds 75% across the complete series. For 20 games, 16 outright wins qualify and 15 do not. Draws and unresolved games remain in the denominator. Report them separately. Retain match score for research comparisons.

**Resuming training.** Preserve the checkpoint and evidence. Keep it frozen unless a gameplay change causes measurable regression, the creator discovers a reproducible exploit or the creator explicitly requests more training. Existing activation and spending limits still apply. Passing the creator test does not promote or release the opponent.

Keep the creator result separate from claims about experienced players as a population. A creator test is independent of the [promotion gate](../../AI_ROADMAP.md#promotion-gates).

## Play and inspection

Make retained compatible checkpoints selectable alongside Sentinel in local single-player through the [shared planner](../adr/0021-shared-local-planning.md). Follow [ADR 0006](../adr/0006-retain-promotion-eligible-checkpoints.md) for external storage, retention and archival. Verify the digest and identify the version actually used. Report unavailable checkpoints explicitly so fallback play cannot count as checkpoint evidence.

**Decision inspection.** After the match, show the alternatives considered, predicted replies, simulated outcomes and actual result. Distinguish what the planner evaluated at decision time from later replay analysis. If the evidence cannot explain a move, say what is missing.

Extend the local dashboard alongside V2.1. Show the strongest validated checkpoint, generation comparisons, strength over time, improvement per compute-hour, opponent and faction weaknesses, replay examples, resource use and recovery curves. Show creator wins and total games separately from bot scores.

## Research operations

**Background training.** Design for bounded, continuous local training with automatic evaluation and checkpoint retention. Report games played, progress against earlier generations, emerging tactics, weaknesses and replay examples. Benchmark the creator’s Mac first. Keep cloud execution possible and quantify the benefit before requesting paid compute. Recovery targets do not increase the [operating limits](../experiments/agent-operations.md#v14-operating-limits) or activate a schedule.

Within an explicitly activated V2 campaign, the agent may select hypotheses, change experimental AI code on isolated branches, run training and comparisons, retain checkpoints, abandon weak approaches and select follow-ups. The [controller](../adr/0023-separate-research-from-arena-execution.md) enforces budgets and tracks recovery. The owner controls activation, spending, rules, major architecture changes, evaluation standards, promotion and releases.

Keep initial limits at zero incremental spend, six local worker-hours and 10,000 simulated games per day, two concurrent experiments and 60 minutes per experiment. Save progress for bounded follow-ups. Charge all work against shared limits. Revisit limits after measuring throughput and improvement per compute-hour. The existing [V1.4 campaign](research-campaign.md) excludes new training.

After three unsuccessful related experiments, reassess the diagnosis. After five, change approach materially. After ten, pause that direction and document the blocker. Review negligible gains alongside failures so a slow improvement cannot justify unlimited work.
