# AI Roadmap

[Competitive AI specification](docs/ai/competitive-ai-spec.md) · [Implementation plan and ticket review](docs/ai/implementation-plan.md) · [Read-only research status command](docs/ai/research-status.md)

## V1 Tactical and V2 Learning

**V1 Tactical** focuses on combat, Command capture and defense, and elimination. The [six tactical formations](docs/ai/tactical-six.md) pair Marine, Scout and Excavator against Zergling, Hydralisk and Shardling. Each opening swaps factions for the return game and has no resource tiles or starting stores. These public cases can expose tactical failures. They cannot establish faction balance or qualify a Challenger.

In the [first public tactical comparison](docs/ai/tactical-six-results.md), Sentinel won seven games, lost four by Command capture and reached the turn limit once. Zerg won both games on Pincer and Screen across the policy swap.

**V2 Learning** aims to beat the creator consistently even after repeated encounters. Keep three to five units per side from the six V1 types, with existing combat, visibility and Command rules. Vary maps, formations and army compositions. Exclude resources, buildings and production. Measure strength on unfamiliar games and recovery time after isolated balance changes. See [why learning comes first](docs/adr/0025-learn-before-expanding-tactical-play.md) and the [delivery plan](docs/ai/implementation-plan.md#v2-learning).

### V2.2A priority · Demonstrate self-improvement

Success means successive generations trained on their own games improve against fixed opponents on unfamiliar starts without new handwritten tactics between generations. The first comparison used 178 distinct teacher decisions and three gradient updates. It tested a single proposal slot. It did not establish a ceiling for spatial learning.

1. **Establish learning.** Run [E01–E05](docs/ai/v2-learning.md#phase-1-experiments) before broad feature sweeps. Measure fitting, generalization, throughput and whether proposals survive search.
2. **Learn from outcomes.** Bring value prediction forward alongside policy learning. Mix search targets and final results. Compare policy alone with policy plus value under the same search budget. Evaluate opponent prediction separately using only information available before simultaneous commitment.
3. **Close the loop.** Play with search, log improved policy targets and outcomes, train, freeze and retest against fixed references. Track learning per worker hour and test cheaper generation settings against strong teachers.
4. **Build the league.** Include prior checkpoints, faction specialists, diverse strategies and exploiters. Measure counters and forgetting. Reserve independent opponents for assessment.
5. **Target persistent failures.** Revisit timing, interception, history, attention and other architecture changes when trained agents show recurring weaknesses.

This sequence takes priority over the historical feature backlog. Start with a planning split of 35% experience generation, 30% training and self-play improvement, 20% independent evaluation, 10% feature comparisons and 5% failure analysis. Count each worker second once. Keep [operating limits](docs/experiments/agent-operations.md), independent strength checks and owner promotion review unchanged. Phase 1 is a one-off local investigation. Later phases and scheduling require separate activation.

### Local opponent

The [creator chose Sentinel](docs/ai/t22.md) for its coordination, challenge and enjoyment. Single player → Default opens with Offline AI enabled at Sentinel Expert (5 seconds). Arena Playtest preselects Handwritten → Vanguard Sentinel. [Balanced remains selectable](docs/ai/sentinel-demo.md). The owner made a one-time exception to the [promotion gate](#promotion-gates) for these playable defaults. The owner separately approved merging into main and releasing [V1 Tactical v1.0.0](https://github.com/Sanghvimanav/godot-hex-strategy-game/releases/tag/v1.0.0). Benchmark settings and qualification findings remain unchanged.

### Historical economy comparisons

In the [elimination-only comparison](docs/ai/sealed-results.md), all 12 games reached the turn limit. In the [Command comparison](docs/ai/command-results.md), all 12 resolved and Sentinel split the series 6–6 with Balanced. Both assessments were blocked. Balanced was the champion in both comparisons.

## Status after supervised pilot #140

The handwritten champion remains the default. Both [smoke comparisons](docs/ai/research-pilot.md) were inconclusive. The [diagnostic replay](docs/ai/pilot-trace.md) found zero replacements across 186 decisions, so these comparisons could not test ranking changes. The [seven-day campaign](docs/ai/research-campaign.md) remains inactive pending separate owner approval. The [scheduler](docs/ai/research-schedule.md) is a simulation.

Use the [implementation plan](docs/ai/implementation-plan.md) for delivery order. The September baseline and A–D milestones below preserve earlier technical priorities.

## Delivery decisions

Work toward Tactical, Learning, Generalization, Strategic and Discovery capabilities. Start with roughly 70% of engineering effort on playing strength and 30% on research infrastructure. The first playable milestone keeps the handwritten evaluator. Test improved reply coverage, coordinated orders, objective resolution and selective continuations. Integrate proven changes into interruptible local single-player and preserve the original opponent with explicit rules compatibility.

Capture player-reported failures locally for development only. After reveal, expose recorded options, scores, uncertainty and outcomes in replays. Start with a small local dashboard built from experiment records. Review at milestones and reserve changes to scope, architecture outside the design, rules, standards, spending, promotion and releases for the owner. Track implementation in the linked GitHub backlog.

### Research and training sequence

Begin bounded autonomous experimentation in V1.4. The Experiment agent may diagnose replay failures, test isolated changes to the handwritten Challenger, compare them against fixed opponents and retain promising research branches. Link each follow-up to measured evidence. Pause at the [approved limits](docs/adr/0018-bound-autonomous-research.md) or when a decision belongs to the owner. Spending, major architecture changes and promotion require owner approval.

Use frozen Sentinel as the [V2 development baseline](docs/ai/v2-learning.md#strength-comparison) and retain Balanced as benchmark champion. V2 starts with search-guided self-play, measures simulation throughput and learning speed, compares checkpoints against fixed opponents and tests tactical generalization. Keep evaluation games out of training. V3 extends these tests to unfamiliar units and abilities. V4 adds economy, production and larger armies. V5 pursues autonomous discovery of strategies and counters.

V2 aims to beat the creator consistently over at least 20 games. Stop routine strength training when the AI wins more than 75% of the full series outright. Keep the checkpoint frozen until a gameplay change causes measurable regression, the creator finds a reproducible exploit or the creator requests more training. Measure **zero-shot strength** separately from recovery through training. Aim to recover within two hours for balance tweaks and overnight for substantial changes on the creator’s Mac. See the [V2 targets](docs/ai/v2-learning.md#recovery-test) for test conditions and operating limits.

## Goal

The first milestone for the **Competitive opponent** is parity with experienced players, including the game creator. The long-term ambition is to discover strategies beyond known human play and approach optimal play. Optimize for winning under fair rules, even when a legal tactic exposes a balance problem. Evaluate enjoyment, personalities and easier difficulty variants separately.

Start with simulation-based search and learned guidance. Keep game rules authoritative and let evidence displace handcrafted strategy over time. Use Micro Arena for early training and tactical diagnostics. Require transfer to larger games under the [full-game promotion gate](#promotion-gates).

Gameplay runs entirely locally without a key or internet connection. Cloud training is allowed. Begin planning when the player starts and return the best available plan if the player finishes early. Target thinking budgets are 100 ms for Easy, 500 ms for Normal, 2 seconds for Hard and up to 5 seconds for Expert. Offline budgets are experiment-specific.

Keep human demonstrations, diagnostic games and untouched evaluation games separate. For Phase 1 the owner designated existing non-tutorial Arena playtests as private demonstrations. Retire their opening families from evaluation for all descendants. Preserve the historical benchmark as provenance only. See [the replay study](docs/ai/human-competition-assessment.md).

The roadmap should improve two things together:

1. **AI decision quality** — generate strong candidate plans, evaluate them correctly, model opponent responses well, and spend search compute efficiently.
2. **Game-backend support for strategy** — keep simulation deterministic and fast while making it easy to add objectives, information, economy, positioning, and other mechanics that create interesting decisions.

Do not treat a stronger value network as the default answer to every AI weakness. Before changing the model, determine whether the failure came from candidate generation, candidate ranking, opponent-response modeling, state representation, or backend/game-rule limitations.

## Competitive planning and training decisions

These are design targets. The implementation and historical evidence follow below.

- Use strategic goals to guide coordinated team plans. Resolve individual orders through the authoritative simulator. Let tactical evidence overturn a strategic preference.
- Prioritize learned proposals for our own plans and prediction of enemy replies. Continue learning state values. Measure the benefit of each component separately against the handwritten approach.
- Combine likely outcomes with deliberate searches for punishing replies. Adapt the opponent model only from observable play in this match. Reset it between games. Never use hidden orders.
- Test selective continuations first, then compare Monte Carlo tree search adapted for simultaneous orders under the same compute budget. Both players commit without seeing the other side's current choice.
- Allow strategically justified [mixed strategies](docs/adr/0017-replayable-mixed-strategies.md). Preserve reproducible comparisons and keep training exploration separate.
- Train and evaluate against an opponent league. Include historical opponents, specialists, agents trained to exploit the strongest opponent and agents trained on human demonstrations. Keep independent evaluation opponents separate from training.
- Treat suspected dominant strategies as balance findings. Surface the replay, starting conditions and attempted counters for human review. The research loop cannot change the game rules or unit balance.
- Run continuing, evidence-driven research within [explicit resource limits](docs/adr/0018-bound-autonomous-research.md). A human retains the promotion decision.

## Architecture decisions

### Representing a position

Use [one player-relative model across factions](docs/adr/0026-learn-from-unit-capabilities.md). Combine a hex-aware spatial encoder with attention over individual units, objectives and resources. Represent units primarily through observable movement, range, health, energy, damage, ability effects, costs and timing. Supply visibility and Command rules. Test transfer with unit identity withheld and with identity as a supplementary input. The simulator decides legality and outcomes. Benchmark against the existing CNN and test graph alternatives before replacing it. Require measured gains before specializing by faction.

Keep an explicit observation history for the match and start learned reasoning with a short sequence of recent turns. Use last sightings and movement constraints to construct plausible hidden positions, then test learned probabilities and representative samples. Memory and belief updates may use only information the player could have observed. Reset both at match start.

### Choosing simultaneous orders

Let learned proposals consider every legal action before pruning. Preserve exploration during training. Offer authored tactics as optional proposals that the planner can combine or discard. Use learned guidance to select promising plans for simulation during play. Measure the search cost needed to maintain strength as learning progresses. Revisit earlier choices when another unit's order creates a better combination. Build a payoff matrix by simulating plausible plans against common opposing replies from the same pre-turn information. Compare expected outcomes and dangerous counters before selecting a plan or mixed strategy. Complete any rows needed by a matrix solver. Preserve simultaneous commitments at deeper search nodes.

### Delivering a decision

Route ordinary single-player, Arena, automated evaluation, self-play, multiplayer bots and debug scenarios through [one decision engine](docs/adr/0021-shared-local-planning.md). Keep explicitly scripted tutorials separate. Start with a legal fallback, improve the plan without blocking input and publish only fully evaluated alternatives. Stop at early submission or the difficulty deadline. Profile fallback, tactical search, reply refinement, continuation and final selection on target hardware before fixing internal time slices.

Train in Python and PyTorch. Benchmark exported models using ONNX Runtime and native alternatives inside Godot. Require CPU inference and allow optional acceleration. Ordinary play can fall back to handwritten planning. Official neural evaluations must report failure if the requested model cannot run.

## Training curriculum and evaluation design

The following decisions guide future work. They do not enable training jobs or alter the evaluation software.

1. Teach movement, range and timing in individual encounters, then use Micro Arena for prediction and survival.
2. Mix in small armies, coordinated fire, sacrifices and command-hex races. Add production and economy decisions, randomized full games and situations designed to exploit known weaknesses.
3. Retain earlier exercises throughout training and sample full games early. Combine constructed cases, procedural variants, natural self-play and mistakes from training-eligible games. Preserve the separation of training, diagnostics and fresh evaluation.
4. Optimize final outcomes. Test intermediate learning signals separately, and reduce or remove them when they encourage losing play. A winning sacrifice must remain preferable to saving material.
5. Allow a [privileged training teacher](docs/adr/0019-training-only-privileged-information.md). Test for hidden information leaks before accepting results.
6. Profile the Godot simulator before moving measured bottlenecks to native extensions. Keep a single implementation of the rules and check simulation parity.

Track retained opponents with ratings, uncertainty, fixed reference opponents and faction and scenario breakdowns. Keep head-to-head results visible so a favorable overall rating cannot hide a repeatable counter. Report [human strength milestones](CONTEXT.md) separately from difficulty settings. Start with the creator, then test independent players on unfamiliar positions and repeated encounters to expose predictable behavior.

See [experiment operations](docs/experiments/agent-operations.md) for budget, cadence, authority and reports.

## Historical baseline — September 8, 2026

The main architecture foundation is in place:

- one canonical pure-state simulator delegates to the same turn-resolution rules used by gameplay;
- legal actions, bounded joint planning, opponent-response search, tactical intents, whole-game rollout, and command-hex victory exist;
- seeded mirrored AI-vs-AI Arena, self-play export, controlled policy exploration, counterfactual answer keys, candidate-level leaf matrices, and selective rejected-candidate continuation exist;
- the first neural value model exists, but the handwritten evaluator remains the gameplay champion/fallback;
- the curated counterfactual suite remains a small tactical regression suite rather than the definition of general strategy.

### Recently completed foundations

- **Candidate Oracle Recall benchmark — merged.** Production candidates are compared with a wider offline teacher under one shared counterfactual answer key, with recall, oracle value gap, severe misses, conditional selection accuracy, compute diagnostics, and loss-stage probes.
- **Broad Candidate Oracle baseline — merged via PR #70.** The run completed partially because expensive continuation states still hit workflow time limits, but it produced enough paired evidence to guide the next work.
- **Batched neural leaf evaluation — merged via PR #72.** Neural opponent-response leaves can be deduplicated/cached and evaluated in batches through the persistent Python/PyTorch runtime while the handwritten path remains unchanged.
- **Canonical state hash + ReplayV1 foundation — merged via PR #76.** ReplayV1 records initial state, submitted simultaneous actions, before/after deterministic hashes, configuration/result metadata, supports deterministic replay verification, and reports the first divergent turn. Initial reason-coded resolution events are included.

### Current evidence

The broad Candidate Oracle baseline requested 40 real self-play decisions at both 2x2 and 4x4. Expensive counterfactual continuation prevented every job from finishing, so treat completion rate as part of the result rather than ignoring hard states.

Successful artifacts:

- **2x2:** 28/40 completed.
- **4x4:** 27/40 completed.
- **Total:** 55/80 completed.

On completed jobs:

- 2x2 candidate recall: **78.6%**;
- 4x4 candidate recall: **88.9%**;
- generation misses: **6 -> 3**;
- severe misses: **3 -> 0**;
- mean oracle-value gap: **0.120 -> 0.041**;
- ranking failures: **3 -> 5**;
- conditional ranking accuracy: **86.4% -> 79.2%**.

The cleaner paired comparison uses the 26 decisions where both 2x2 and 4x4 completed:

- recall improves **76.9% -> 88.5%**;
- generation misses fall **6 -> 3**;
- severe misses fall **3 -> 0**;
- mean oracle gap falls **0.127 -> 0.042**.

4x4 recovered five 2x2 generation misses and regressed on two states. This is enough evidence to conclude that wider candidate coverage can materially improve plan generation, but simply widening the current beam is too expensive to be the final answer.

The same experiment exposed the next quality bottleneck: **ranking becomes more important once better candidates are available.** Candidate generation improved at 4x4, while conditional ranking accuracy fell.

The remaining engineering bottleneck is **counterfactual continuation cost**. Several Hydra crossfire, Scout kite, Worker screen, Attrition, and Fester siege states still approach or exceed the workflow's 40-minute shell timeout. Do not rerun the full 80-job baseline by default; after continuation-cost improvements, rerun only missing cells and targeted residual generation misses.

Other useful evidence remains:

- a prior 64-game 2×2 versus 4×4 Arena comparison showed no aggregate strength gain despite roughly triple the simulations. The separate frozen 4×4 fast Arena diagnostic averaged about 5.35 seconds per handwritten decision.
- the September 2026 frozen fast-arena 4x4 diagnostic showed candidate recall was a major confound in earlier 2x2 evaluator comparisons; handwritten won all 12 decisive games and neural won 0;
- 4x4 is materially more expensive than 2x2 and remains a diagnostic/search-quality budget rather than an automatic gameplay default;
- Value Model Experiment #73 produced roughly **75.4% held-out nonterminal winner-prediction accuracy** versus roughly **71.2%** for the handwritten evaluator, but counterfactual tactical ranking still exposed neural weaknesses;
- the neural evaluator therefore remains experimental evidence, not the gameplay champion.

## September sequencing

Completed foundation:

**candidate-recall oracle -> batched neural evaluation -> canonical hash / ReplayV1**

Preferred next sequence:

**candidate-generation/refinement experiments -> stronger sibling-ranking data -> continuation-cost reduction -> risk-aware response scoring -> selective deeper search -> opponent league -> learned policy prior -> personality/fun tuning.**

Backend work should continue in parallel where it improves simulation speed, richer objectives, replay/debugging, or strategic mechanics.

## AI improvements

### 1. Candidate Oracle Recall benchmark — implemented and baselined

The benchmark is now a standing diagnostic/teacher rather than the next implementation task.

Use it to answer three separate questions:

1. **Candidate oracle recall:** did production search generate a near-best plan at all?
2. **Oracle value gap:** when it missed, how strategically costly was the miss?
3. **Selection accuracy conditional on recall:** when a near-best plan was present, did the evaluator/search ranking actually choose it?

Keep the oracle offline-only. Use severe misses and residual generation misses for candidate-generator experiments, mistake mining, and future sibling supervision.

Do not spend compute rerunning the entire broad baseline unless a major search architecture change makes a new baseline necessary. Prefer targeted reruns of previously missing cells and residual misses after the continuation path is cheaper.

### 2. Batched neural leaf evaluation — implemented

PR #72 added:

- batched neural requests and one/few PyTorch forwards for multiple leaf states;
- deterministic state deduplication/cache support;
- batching of opponent-response leaves per own plan when the neural evaluator is enabled;
- timing and batch diagnostics;
- fail-closed neural behavior;
- correct accounting for all simulations already executed by a batch.

The handwritten evaluator path remains unchanged. Batching reduces inference/IPC overhead; it does **not** reduce game-simulation or long counterfactual-continuation cost by itself.

Future performance work should measure simulation, serialization/IPC, encoding, inference, and continuation time separately before making the network larger.

### 3. Improve candidate generation with portfolio seeds and local refinement

The oracle baseline supports investing here, but not through brute-force width alone.

- Keep the existing bounded beam as baseline/fallback.
- Add a feature-flagged **portfolio/refinement generator** that begins from strategically distinct complete-team plans and locally improves them.
- Generic portfolio seeds should include where applicable:
  - focus/commit;
  - hold/defend;
  - reposition/flank;
  - disengage/preserve;
  - objective pressure;
  - screening/interception;
  - production/resource tempo.
- Evaluate complete plans through the real simulator/search; templates only propose ideas.
- Refine by changing one unit action at a time for a bounded number of iterations.
- Preserve several strategically diverse local optima instead of collapsing immediately to one seed.
- Compare beam, wider beam, portfolio/refinement, and hybrid approaches using:
  - candidate oracle recall;
  - oracle value gap;
  - severe misses;
  - simulations;
  - wall-clock time;
  - same-budget Arena strength.

**Promotion target:** beat 4x4's candidate-quality gains at lower or comparable compute rather than simply making the beam wider.

### 4. Strengthen sibling-ranking supervision

The broad baseline shows ranking is increasingly important once good candidates are present.

Keep terminal game outcome as the broad value target, but make pairwise sibling data concentrate on decisions that distinguish good strategic ranking.

- Hold the modeled opponent response fixed across own-plan siblings when possible.
- Ground labels in real simulator continuations rather than handwritten evaluator imitation.
- Primary ordering remains `win > draw > loss`.
- Faster wins may break ties at lower weight.
- Do not reward slower losses merely for surviving longer.
- Leave unresolved comparisons unlabeled.

Expand the sibling pool with:

1. **Oracle/refined siblings** from strong offline/refinement candidates.
2. **Hard siblings** from neural-vs-handwritten disagreements, close scores, and meaningful oracle-value gaps.
3. **Local perturbations** around strong plans by changing one unit action at a time.
4. **Mistake mining** from Arena/self-play/oracle failures.

Track overall and family-specific sibling-ranking accuracy. Candidate recall and ranking accuracy should be reported separately so one does not hide the other.

### 5. Reduce continuation cost before expanding offline diagnostics

The broad baseline showed the expensive part is often deep counterfactual continuation, not the initial candidate search.

Investigate in this order:

- canonical-state caching/transposition reuse across repeated continuation states;
- deduplication of equivalent candidate/response continuation branches;
- profiling of simulator state-copy and repeated rule-query hotspots;
- earlier safe termination when winner/value bounds are already decisive;
- adaptive continuation budgets based on uncertainty/importance;
- parallelism across independent continuations where deterministic reproducibility is preserved.

The goal is to make the answer key and teacher cheap enough to finish targeted hard states without weakening its meaning.

### 6. Improve neural state representation before increasing network size

- Keep explicit own/enemy command-hex channels.
- Add command occupancy/capture progress and strategically important status effects where report cards show missing information.
- Add terrain/resource/objective features as those systems become meaningful.
- Add observation/fog features only after the backend exposes a canonical player-observation state.
- Keep the current small residual CNN until input quality, candidate coverage, supervision, and runtime are no longer larger constraints.

### 7. Improve opponent-response scoring after candidate/ranking quality is stronger

The current worst-response-first/maximin approach is a strong safety baseline but can be overly conservative when one modeled response is implausible.

- Preserve forced-loss detection and adversarial stress cases.
- Experiment with risk-aware scores combining likely-response expected value with downside protection.
- Keep adversarial/best-response value visible separately.
- Consider restricted zero-sum matrix-game solves over the existing candidate x response payoff matrix for hard-AI experiments.
- Promote only after same-budget Arena evidence shows stronger play without reckless tactical failures.

### 8. Add selective multi-turn search, not uniform deeper search

Keep one simultaneous turn plus strong leaf evaluation as the normal default.

Use deeper continuation only on unstable/important decisions such as:

- near-terminal positions;
- objective capture races;
- high evaluator disagreement;
- close top candidate scores;
- sacrifice/tempo decisions with deliberately delayed value;
- large oracle/production uncertainty.

Compare selective depth against equivalent compute spent on candidate diversity/refinement.

### 9. Build an opponent league before relying on learned-policy self-play

Once candidate generation and value ranking are stronger:

- preserve historical champions/checkpoints;
- add simple strategic archetypes such as objective pressure, preservation, production/economy, and tactical commit;
- evaluate exploit gaps against the league rather than only the newest self-play policy;
- use league games to produce varied hard decisions for training.

### 10. Add a learned policy/prior only after search-generated targets are strong

Do not teach a policy merely to imitate current production-search blind spots.

- Distill priors from oracle/refined search and strong trajectories.
- Prefer factorized per-unit or joint-plan-component priors before a flat combinatorial joint distribution.
- Use learned priors to allocate search budget first, while retaining simulator/search safety.
- Preserve tactical-intent diversity, objective recall, and a small exploration floor.
- Judge the prior by candidate recall and full-game strength **per unit of compute**.

### 11. Tune difficulty and personality after strength is measurable

Use search/refinement/continuation budgets, risk tolerance, evaluator strength, and strategic priors rather than hidden stat cheats. Easier AI should make controlled, legible mistakes rather than random actions. Validate raw strength and player preference separately.

## Game backend improvements that unlock better AI and a better game

Keep one canonical simulation authority. Do not create an AI-only rules engine.

### 1. Canonical state/hash layer — hash implemented; indexing/performance work remains

PR #76 added deterministic canonical state hashing and connected it to ReplayV1 verification. Continue with:

- thin canonical indexes such as `unit_by_id`, occupancy-by-cell, and group lookup where profiling shows repeated scans;
- separation of static scenario/unit-definition data from frequently copied dynamic state where useful;
- profiling before introducing more complex delta/scratch-state simulation;
- reuse of the canonical hash for safe caches/transposition-style continuation reuse where semantics allow it.

Keep the dictionary-based state format unless profiling proves it is the dominant bottleneck.

### 2. Keep `TurnExecutionCore` canonical, but modularize its internals

As complexity grows, split responsibilities behind the canonical facade into pure resolver/rule modules such as movement/collision, combat/targeting, effects/status, economy/production, objectives/victory, and shared rule queries.

This is an internal modularization task, not permission to fork gameplay and AI rules.

### 3. Generalize objectives and scenarios

The command hex solves stalling pressure but should not become the only geometry the AI learns.

Introduce data-driven `ScenarioDefinition` / `ObjectiveDefinition` concepts that can express command capture, multiple control points, escort/defend, survival/escape, resource pressure, production races, and procedural geometry without bespoke engine branches.

### 4. Add a canonical player-observation API before fog/scouting mechanics

Before imperfect information exists, define exactly what each player can observe. Human clients and gameplay AI should use the same observation contract so fair-play guarantees are testable.

### 5. Prefer generic traits/effect operators over unit-specific rule branches

Compose new mechanics from reusable concepts such as damage, stun, movement modification, interception, spawning, resource transfer, capture progress, vision, and timed effects.

### 6. ReplayV1 foundation — implemented; enrich over time

PR #76 implemented the backend/debugging foundation:

- versioned ReplayV1 data;
- initial state and submitted simultaneous actions;
- configuration/rules/result metadata;
- before/after deterministic state hashes;
- deterministic replay through the canonical simulator;
- exact first-divergent-turn reporting;
- initial reason-coded events;
- round-trip and tamper regression tests.

Do **not** build a separate replay rules engine. Future work can incrementally add richer reason codes, automatic Arena/self-play replay emission, and visual playback using the existing replay data.

### 7. Add invariants and metamorphic tests for simultaneous resolution

Expand beyond authored examples with properties such as:

- deterministic replay of identical state/actions/config;
- mirrored/rotated equivalent states resolve equivalently when rules are symmetric;
- faction/name permutations do not change rule semantics;
- conservation rules hold where applicable;
- no impossible occupancy after resolution;
- objective capture occurs at the defined full-turn boundary;
- AI simulation and gameplay execution produce identical next states for identical inputs.

### 8. Prioritize mechanics that create simultaneous strategic prediction

Favor mechanics that create meaningful prediction, commitment, positioning, information, objective, and tempo tradeoffs. Strong candidates include interception/overwatch, telegraphed attacks, terrain/cover, multiple objectives, production/reinforcement pressure, and support/screening mechanics.

Do not add abilities solely for variety; add mechanics that create genuinely new decisions.

## Arena and benchmark efficiency policy

Spend compute on **more independent seeded positions before wider search** by default.

- **2x2:** cheap regression/baseline signal.
- **4x4:** preferred diagnostic when candidate recall/evaluator quality may be hidden by 2x2 width.
- **6x6/8x8/offline oracle:** teacher/diagnostic budgets, not automatic gameplay defaults.

Use mirrored pairs, stable seeds, and separated training/evaluation seeds. Record outcome, unresolved rate, termination reason, decision time, simulation count, candidate-intent coverage, candidate recall, oracle gap, and conditional selection accuracy where practical.

Do not assume a larger search budget is stronger. Compare quality **per unit of compute**.

For expensive broad diagnostics, isolate independent decisions/jobs so one pathological state does not erase useful results. Partial completion should be reported explicitly rather than silently filtering slow states.

## Counterfactual regression policy

Keep the curated suite small — roughly 4-6 stable tactical regressions. Do not use it as the definition of general strategy.

When rules change, update/remove cases whose old answer is no longer naturally correct. Add a new case only when self-play, Arena, oracle analysis, or playtesting reveals a recurring embarrassing tactical mistake worth guarding against.

Use Arena strength, candidate recall/value gap, self-play outcomes, sibling ranking, and held-out value performance as the evolving measurements.

## Self-play exploration policy

Training exploration stays off during evaluation. A competitive mixed strategy may sample from a calculated distribution during both play and evaluation. Record the decision seed and completed search work for replay. Compare variants across multiple predeclared seeds. Training may occasionally select a non-best plan only from a small near-best prefix and only within a bounded worst-case score gap. Every exploration choice must be reproducible from recorded state/profile/seed provenance.

Export exploration supervision only after the trajectory actually diverges from its greedy reference. Do not use unconstrained random legal actions.

## Sibling-ranking supervision policy

Ranking supervision must be grounded in real simulator continuations and split by held-out scenario families to prevent leakage.

As the oracle/refinement system improves, increasingly source sibling pairs from:

- oracle/refined candidates;
- local perturbations around strong plans;
- evaluator disagreements;
- meaningful oracle-value gaps;
- actual Arena/self-play mistakes.

Report overall and family-specific ranking accuracy. Do not let the dataset become a closed loop over only the plans the current bounded generator already knows.

## Promotion gates

A Challenger must earn at least **55% match score against the current champion** with statistical evidence of improvement, improve on unfamiliar maps, retain earlier tactical skills without material regression, and avoid major new weaknesses in the opponent league. Require fair information, legal play and compliance with the relevant turn budget. A human makes the promotion decision. Use cheap screening before independent confirmation. Freeze the Challenger before opening the sealed evaluation pool. Score wins as one, draws as half and losses as zero. Require the lower bound of the 95% confidence interval to exceed 50%. Estimate uncertainty across independent openings, keeping faction swaps and repeat seeds together. Report turn caps separately and show sensitivity to scoring them as losses. Require at least 80% resolution on decisive full-game benchmarks. If competent opponents cannot reach that level, review the fixture design and turn limit before using it. Allow no new critical tactical failures. Investigate family declines exceeding five percentage points and material regressions for either faction before promotion. These investigation thresholds do not automatically determine the outcome.

Predeclare each hypothesis's compute limit and confirmation sample size or valid sequential procedure. Stop at the limit and record inconclusive results when evidence is insufficient. Do not repeatedly retest the same claim until it passes. The interval method is proposed in the implementation plan.

Keep four pools separate under the [evaluation policy](docs/adr/0022-sealed-promotion-evaluation.md). Use development cases for debugging, validation for selection, sealed openings for promotion and independent human games for human-strength claims. Apply the [Phase 1 demonstration rules](docs/ai/v2-learning.md#phase-1-experiments) to reclassified recordings. Never train on creator tests or independent evaluation games.

[Micro Arena is diagnostic](docs/adr/0020-full-game-promotion-evidence.md). Preserve historical verdicts under their original criteria. A pass from the earlier automated gate alone cannot qualify a new Challenger. Component checks below complement full-game evidence.

See the [full-game review contract](docs/ai/full-game-gate.md) for implementation and required owner approval. The [readiness report](docs/ai/full-game-readiness.md) tracks blockers to confirmation.

### Candidate-generator promotion gate

A candidate generator must improve near-oracle recall and/or reduce oracle-value gaps/severe misses without unacceptable decision-time cost. It must preserve deterministic behavior, objective/intent coverage, and same-budget full-game strength.

### Neural evaluator promotion gate

The first neural gameplay milestone remains:

**same search budget + neural evaluator vs same search budget + handwritten evaluator on frozen mirrored Arena seeds.**

A neural candidate should improve full-game strength, counterfactual decision quality, and held-out sibling ordering before replacing handwritten evaluation.

Interpret evaluator failures only where candidate recall is adequate.

### Learned-policy promotion gate

A learned prior must improve candidate recall and/or full-game strength **per unit of search compute** before replacing handcrafted proposal/pruning as default.

## Historical technical milestones

### Milestone A — Search quality and speed foundation

**Completed**

- Candidate Oracle Recall benchmark and severe-miss mining.
- Broad Candidate Oracle baseline sufficient to establish candidate-generation and ranking priorities.
- Batched neural leaf evaluation with cache/dedup/timing diagnostics.
- Deterministic canonical state hash.

**Next**

- Portfolio/refinement candidate generator behind a feature flag.
- Profile and reduce expensive continuation/state-copy/repeated-evaluation hotspots.
- Add canonical indexes only where profiling justifies them.

**Gate**

- Better candidate recall/value gap at comparable compute.
- No deterministic/regression failures.
- Material improvement in hard-state diagnostic completion/runtime.

### Milestone B — Better decision policy

**Completed foundation**

- ReplayV1 deterministic replay/hash verification and initial reason-coded events.

**Next**

- Train sibling ranking from production + oracle/refined + mistake-mined siblings.
- Add family-level sibling diagnostics.
- Experiment with risk-aware opponent-response scoring after ranking data improves.
- Modularize `TurnExecutionCore` internals without creating another rules engine.
- Add generic objective/scenario definitions.

**Gate**

- Lower serious tactical regret.
- Better conditional selection accuracy when a near-oracle candidate is available.
- No increase in passive/pathological-loop behavior.
- Same-budget Arena improvement against the champion.

### Milestone C — Strategic depth

**AI**

- Selective multi-turn continuation triggers.
- Historical champion/archetype opponent league.
- Value-model training across richer scenario families.

**Backend/game**

- Data-driven scenario/objective catalog.
- Canonical player-observation API.
- A small number of strategically distinct mechanics emphasizing prediction, information, multi-objective pressure, and tempo-vs-production decisions.

**Gate**

- No single strategy dominates procedural scenario variants.
- Exploit gaps against historical/archetype opponents shrink.
- Blind playtests report multiple viable plans and readable AI behavior.

### Milestone D — Learned policy and personalities

**AI**

- Distill policy priors from stronger search/oracle targets.
- Factorized per-unit prior plus coordination/joint-plan signal.
- Difficulty and personality through budgets, risk, and strategic priors.

**Backend/game**

- Expand generic traits/effect operators.
- Expand scenario/asymmetry catalog only after objective/observation abstractions are stable.

**Ship gate**

- AI beats the previous champion at equal compute.
- Candidate recall and tactical regret improve.
- Turn-time budget is met.
- Objective/fog/loop cases pass.
- Human preference improves in blind playtests.
