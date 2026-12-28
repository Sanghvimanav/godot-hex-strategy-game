# Competitive AI · implementation plan and GitHub backlog

**Delivery plan** · [Program spec and decisions Q1–52](competitive-ai-spec.md) · [Research](competitive-ai.md) · [Assessment](human-competition-assessment.md)

**First demonstration:** replay a familiar loss, identify which dangerous attack was missed and show whether a different choice survives the same human orders. **First playable release:** ordinary single-player with a fair, interruptible tactical opponent and enough evidence to judge its strength. The handwritten champion remains selectable throughout.

## GitHub review

[Program specification](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/101) · [V1 Tactical](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/102) · [V2 Strategic](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/103) · [V3 Learning](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/104) · [V4 Adaptive](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/105) · [V5 Discovery](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/106)

The T and A series record original scope and dependencies. Use [Tactical closeout](#tactical-closeout) for the current sequence. Check the linked tickets for status and the [revision map](revision-map.md) for historical experiments.

## How the backlog works

Use [Sanghvimanav/godot-hex-strategy-game](https://github.com/Sanghvimanav/godot-hex-strategy-game) for this work.

| Object | Purpose | Example |
|---|---|---|
| Program spec issue | Holds user outcomes, constraints, decisions and links to generation plans | Competitive AI |
| Generation tracking issue | Groups related issues and records the owner’s exit decision | V1 Tactical |
| GitHub milestone | Groups a demonstrable checkpoint across both workstreams | V1.1 Replay and diagnose a loss |
| Implementation sub-issue | One independently verifiable behavior, usually one PR | T03 Compare four replies against a shared pool |
| Experiment record | Answers a measured question with immutable conditions, results and cost | Did an alternative attack cover a lethal destination? |
| Promotion review | Human decision on one frozen candidate | Keep the champion or promote the Challenger |

T numbers remain stable review IDs. The approved tickets are published in dependency order under the Tactical tracker. Each has the existing `ready-for-agent` label. Pull work only when its blockers are closed. Track an explicit human decision separately from work an agent can finish. A milestone groups outcomes and does not block unrelated work. Leave later generations at capability level until evidence supports detailed tickets.

**Issue body:** parent, player or reviewer outcome, scope and exclusions, testable acceptance criteria, dependency links, test and evidence requirements, relevant decisions, and experiment budget if applicable. Link the PR and evidence on completion. Split anything that needs multiple independent reviews. Keep experiments that may fail separate from tickets that change the default.

## Reuse before building

Historical baseline inspected at `4550cd3`, 12 commits ahead of the tracked main branch. The worktree includes other edits. Pin an agreed revision before making comparisons. Verify which local changes are available in a clean checkout. Do not merge unrelated work into the baseline.

- Existing GitHub issues [#90](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/90) through [#100](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/100) cover experiment records, capture, lifecycle and recovery. Cross-link them. Check [#93](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/93) for reusable eligibility checks. Open issue status alone does not identify missing code.
- Review [#77](https://github.com/Sanghvimanav/godot-hex-strategy-game/pull/77) for the human benchmark and its dependent [#80](https://github.com/Sanghvimanav/godot-hex-strategy-game/pull/80) for 4×5. Reuse verified parts. The smoke check does not establish Balanced performance. The seven games are diagnostic only.
- Revisit [#85](https://github.com/Sanghvimanav/godot-hex-strategy-game/pull/85) through [#89](https://github.com/Sanghvimanav/godot-hex-strategy-game/pull/89) before new neural or tree-search work. Do not inherit obsolete Micro-only promotion rules from [#82](https://github.com/Sanghvimanav/godot-hex-strategy-game/pull/82).
- The existing collector still contains the old gate. Preserve historical verdicts, require the revised gate for new reviews and first verify support for handwritten-versus-handwritten comparisons.

## V1 · Tactical

Initial engineering allocation is roughly 70% playing strength and 30% research infrastructure. This is a priority guide, not a split of the spending ceiling. Carry one small change through replay, live play and independent evaluation before scaling training. Each row links to its live ticket, with a concrete test or demonstration. A dash means no ticket blocker.

### [V1.1 · Replay and diagnose a loss](https://github.com/Sanghvimanav/godot-hex-strategy-game/milestone/1)

| ID | Ticket | Blocked by | Acceptance and demo |
|---|---|---|---|
| [T01 · #107](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/107) | Freeze the original opponent | — | Pin revision, rules, seeds and profiles. Reproduce a matched pair from a clean checkout. Record compatibility and a way to rerun the original opponent. |
| [T02 · #108](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/108) | Reproduce the human benchmark | [T01](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/107) | Reconcile #77. Account for seven games, five tutorial turns and 35 scored decisions. Verify recorded 4×4 actions and worst scores or explain discrepancies. Exclude every game from training and confirmation. |
| [T03 · #109](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/109) | Attribute missed attacks | [T02](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/108) | Freeze four own plans and a common enemy source pool. Complete pruned rows offline. Identify missing replies, discarded replies, missing own options and ranking errors. Show the five elimination turns individually. |
| [T04 · #110](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/110) | Align command-hex outcomes | — | Compare search, rollout and live outcomes for entry, full hold, holder replacement, simultaneous capture and elimination on capture. Use the shared adjudication rules and preserve required history. |
| [T05 · #111](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/111) | Audit existing evidence and classify datasets | — | Reconcile #90–100 with reachable revisions. Register the four pools, reject seed or trace leakage and demonstrate a retired sealed case cannot be reused for confirmation. |

**Review:** reproduce the three familiar openings. Explain why adding replies saved two immediate losses and where it did not help, or report uncertainty. Confirm the objective tests agree. Reproduction is diagnostic, never a promotion run.

### [V1.2 · Test a stronger tactical opponent](https://github.com/Sanghvimanav/godot-hex-strategy-game/milestone/2)

| ID | Ticket | Blocked by | Acceptance and demo |
|---|---|---|---|
| [T06 · #112](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/112) | Record a bounded handwritten comparison | [T01](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/107), [T05](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/111) | Reuse the record system for two handwritten policies with unique identities. Capture caps, simulations, latency, costs and replay links. Show that missing provenance or exhausted capacity blocks a measured run. |
| [T07 · #113](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/113) | Cover a second threatened destination | [T03](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/109), [T06](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/112) | Test one different attack in four slots with fixed inputs. Preserve retreat and objective coverage. Report saved and newly lost positions against unchanged Balanced. |
| [T08 · #114](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/114) | Coordinate two friendly orders | [T03](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/109), [T06](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/112) | Test local edits for focus fire, split coverage and escape. Show a case where a joint edit matters. Report candidate coverage, legality and extra work. |
| [T09 · #115](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/115) | Compare search widths in full games | [T04](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/110), [T06](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/112), [T07](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/113) | Run unchanged 4×4, revised 4×4, 4×5 and 4×8 on matched validation openings. Separate fixed-pool results from live search. Report actual work, p95, terminal outcomes and regressions. |
| [T10 · #116](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/116) | Test selective second turns | [T04](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/110), [T06](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/112) | Continue one extra turn on lethal threats and imminent captures. Compare with spending the same budget on breadth. Record when no additional depth fits. |
| [T11 · #117](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/117) | Assemble the best supported tactical variant | [T08](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/114), [T09](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/115), [T10](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/116) | Compare isolated changes and their combination under the same budget. Include only supported improvements. Produce a named candidate with a replayable configuration or report no qualifying improvement. |

**Review:** demonstrate what changed in search, which changes were rejected and why. A negative result closes the experiment. If no variant improves play, revisit the measured failure before scheduling confirmation.

### [V1.3 · Play and inspect an offline match](https://github.com/Sanghvimanav/godot-hex-strategy-game/milestone/3)

| ID | Ticket | Blocked by | Acceptance and demo |
|---|---|---|---|
| [T12 · #118](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/118) | Plan from the player's observations | — | Expose visible state and legitimate sighting history. Change hidden units, private resources and unrevealed orders independently. Fixed-work decisions must stay identical for identical observations. Reset on a new match. |
| [T13 · #119](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/119) | Finish a no-key single-player match | [T12](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/118) | Route one ordinary two-sided scenario through GameplayAI. Apply legal stable-ID orders once per turn. Verify both factions, duplicate planning events and unchanged drill behavior. |
| [T14 · #120](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/120) | Interrupt planning safely | [T13](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/119) | Keep a legal fallback ready before background search. Submit immediately, mid-search and at the deadline. Verify responsive UI, one commitment, no late result overwriting the next turn and reproducible completed work. |
| [T15 · #121](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/121) | Play the tactical candidate locally | [T11](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/117), [T14](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/120) | Offer the experimental opponent in Arena and supported ordinary scenarios. Verify all four difficulty deadlines on representative CPU hardware. Report unsupported scenario types explicitly and preserve the default. |
| [T16 · #122](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/122) | Report and replay a mistake | [T13](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/119), [T05](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/111) | After reveal, save an inspectable local diagnostic with observations, orders, version, seed, completed work and optional player note. Replay with the original opponent. Exclude it from training and fresh evaluation. |
| [T17 · #123](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/123) | Explain a decision after reveal | [T16](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/122) | Show scored alternatives, threats, selected orders and actual outcome. Mark incomplete rows, missing information and uncertainty. No live order leakage. |
| [T18 · #124](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/124) | View experiment progress locally | [T06](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/112) | Derive champion, results, failed scenarios, timing, replay links and monthly cost from records. Show unavailable data honestly. Test an empty catalog and one comparison. Keep sealed details private. |

**Review:** play without credentials, submit early, finish a match, flag a mistake and inspect it. Demonstrate the candidate in both Arena and ordinary play. An experimental preview does not change the default.

### [V1.4 · Decide whether to release](https://github.com/Sanghvimanav/godot-hex-strategy-game/milestone/4)

Track bounded autonomous research separately under #130. Follow the [operating limits, research priorities and plateau rules](../experiments/agent-operations.md#v14-operating-limits). Demonstrate a linked follow-up, a budget stop, a recorded negative result and a daily dashboard summary. Keep validation PRs separate from owner decisions on promotion and release.

| ID | Ticket | Blocked by | Acceptance and demo |
|---|---|---|---|
| [T19 · #125](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/125) | Enforce the full-game promotion standard | [T06](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/112) | Version the gate. Exercise pass, fail, inconclusive, leakage, incompatible rules, low resolution and old-gate fixtures. Preserve old records. Require human approval of evaluation changes before use. |
| [T20 · #126](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/126) | Screen tactical regressions and specialist opponents | [T11](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/117) | Test unseen variants of predictive fire, objective rush and retreat punishes alongside earlier tactical checks. Preserve a separate sealed sample. Report results per faction and family. |
| [T21 · #127](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/127) | Confirm a frozen candidate independently | [T15](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/121), [T19](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/125), [T20](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/126) | Freeze identity, rules, device, compute, decision limits and sample plan. Run sealed mirrored games once under the predeclared protocol. Produce evidence and a verdict, including inconclusive when appropriate. |
| [T22 · #128](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/128) | Prepare the V1 review and rollback | [T17](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/123), [T18](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/124), [T21](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/127) | Deliver a playable build, comparison report, creator playtest, preference and usability notes, known failures and verified rollback. Record separate owner decisions on promotion and release. A failed gate leaves the default unchanged. |

### Tactical closeout

Arrows show prerequisites. Independent branches can proceed concurrently. Implementation work does not authorize measured runs, training, sealed access or release.

```mermaid
flowchart LR
  A["154 Freeze Sentinel"] --> B["157 Offline Expert"]
  B --> C["158 Fresh screen"]
  B --> F["159 Strategic search"]
  C -->|Pass| Q["127 Independent confirmation"]
  D["155 Evaluation tools"] --> Q
  Q --> R["128 Owner review"]
  E["156 Training safeguards"] --> G["160 Learned plans"]
  E --> H["161 Value ranking"]
  G --> I["162 Component comparison"]
  H --> I
```

Start [#154](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/154), [#155](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/155) and [#156](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/156) independently. Keep Balanced as champion, Coordinated and Combined as frozen controls, and ordinary defaults and the Arena picker unchanged. Reconcile #90 and #96 before adding experiment storage.

| Work | Depends on | Required evidence |
|---|---|---|
| [#154](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/154) Freeze Sentinel | — | Audit local `ai/arms-integrate@e309000` against main `108fa39`. Pin and test exact source, settings, rules, controller and device. Reproduce orders through the first divergence in both private Worker Screen recordings. Check sight, Scout memory, Excavator tracking, Command defense and the Zergling trade. Inspect Terran on Hydra Crossfire against Combined and Baneling Flank against Balanced. Distinguish missing plans, ranking, cutoffs and player choices. Keep caps unresolved. |
| [#157](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/157) Verify opt-in Expert | [#154](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/154) | Prove effective settings through GameplayAI in ordinary play and both development runner seats. Test early submission, legal fallback, fair memory reset, replay and a five-second hard stop. Restore the original build and settings and reproduce its behavior. Start #128 preparation here. |
| [#158](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/158) Screen once | [#157](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/157) | Repeat T20 for the frozen build on unused predictive fire, rush and retreat variants. Mirror against Balanced at equal time on unfamiliar maps. Separate development from validation. Report uncertainty, faction and family changes, caps, changed orders, work and latency. Stop on disqualification without substitution or tuning. |
| [#155](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/155) Prepare independent confirmation | — | Independently review representative maps, victory rules, production, caps, deadlines and audit. Prove both assignments, replay identity, mismatch rejection and single use with synthetic cases. Measure validation variance and resolution. Exclude the 64 exposed variants of one economy map from confirmation. |
| [#156](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/156) Verify training data and throughput (#101) | — | Reuse self-play export and ReplayV1. Reject absent or overlapping training pools, including silent inheritance of Arena seed 1701. Exclude human and diagnostic traces, validation and sealed games. Reproduce shard hashes, observations and terminal labels. Test hidden-order invariance, split by family and record checkpoint ancestry. |

For [#156](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/156), after authorization use one local worker at USD 0 incremental. Stop at four training-only games or ten aggregate minutes, whichever comes first. Record complete games and usable rows per hour, replay failures and resource use to size collection only. Across experiments enforce the [operating limits](../experiments/agent-operations.md#v14-operating-limits) of 60 minutes each, six local compute hours and 10,000 games daily, at most two concurrent.

**Decision path**

- Preserve T21 and T22 prerequisites. If [#158](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/158) fails or [#155](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/155) is unavailable, recommend against promotion and shift effort to learning. Leave #127, #128 and #102 open unless the owner revises scope. A new tactical attempt needs a reproducible blocker and a new decision.
- Only after [#158](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/158) passes and [#155](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/155) is ready, size #127 from validation variance and compute. Freeze opening groups, repeats, device, versions and caps. Require independent evaluator and owner approval of the exact protocol and conditions before sealed access. Run once under the [full-game gate](full-game-gate.md), archive the verdict and never tune on sealed results.
- Present even failed or inconclusive confirmation at #128 and retain Balanced on those outcomes after owner review. Reconcile diagnostic, attack coverage and offline demos against #102. A pass permits owner review only. Decide preview, promotion and release separately. Changing the default also requires playability and blind preference checks. Human parity requires independent human evidence.

Keep interrupted Track A separate from Vanguard and #130 automation. Preserve 12 diagnostics and 32 controls. The 32 unplayed Challenger games and 128 queued league games require separate recovery authority. Do not pool results or restart the campaign for V1.

### V1.4A · Autonomous AI Research

[Milestone 5](https://github.com/Sanghvimanav/godot-hex-strategy-game/milestone/5) · [Published specification #130](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/130) · [Local specification](v14a-spec.md) · [Campaign protocol](research-campaign.md) · [Execution decision](../adr/0023-separate-research-from-arena-execution.md) · [Operating limits](../experiments/agent-operations.md#v14-operating-limits)

The [supervised pilot](research-pilot.md) completed with inconclusive comparisons. See [why the orders matched](pilot-trace.md). Campaign activation remains a separate owner decision. Keep the separate V1.4 and retreat research branches available as frozen inputs.

| Phase | Ticket | Direct blockers | Demonstration |
|---|---|---|---|
| 1 | [A01 · #131](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/131) Queue a frozen Experiment and inspect it after restart | None | Restore queued and running work after restart without duplicate dispatch. |
| 1 | [A02 · #132](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/132) Enforce shared budgets and a persistent emergency stop | None | Two workers cannot spend the same capacity. Pause heavy work on battery. |
| 1 | [A03 · #133](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/133) Run a matched Arena comparison from the queue | A01, A02 | Run a frozen comparison, retain game IDs and verify results. |
| 1 | [A09 · #134](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/134) Recover interrupted work without replaying completed games | A01 | Interrupt a worker, recover evidence and protect retained artifacts. |
| 2 | [A04 · #135](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/135) Compare historical opponents with uncertainty | A03 | Show rating uncertainty, matchup results and faction splits for versioned opponents. |
| 2 | [A05 · #136](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/136) Rank recurring weaknesses and replay new losses | A03 | Link a recurring failure to replay evidence and estimate its impact. |
| 2 | [A06 · #137](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/137) Choose evidence-backed follow-ups and stop at plateaus | A04, A05 | Link a result to a justified follow-up and demonstrate plateau handling. |
| 3 | [A07 · #138](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/138) Inspect research and replays in a read-only dashboard | A04 | Inspect results and replay a failure without changing research state. |
| 3 | [A08 · #139](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/139) Schedule bounded checks and deliver research reports | A06, A09 | Skip idle checks, report daily and escalate qualifying events. |
| 4 | [A10 · #140](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/140) Demonstrate the loop and submit a supervised pilot report | A07, A08 | Complete a bounded cycle, record a negative result and stop safely without changing gameplay defaults. |

**Review checkpoints**

1. Run A01 and A02 in parallel. Start A09 using interrupted fixtures after A01. A03 integrates real execution after both A01 and A02. Verify recovery with actual Arena evidence before enabling scheduling.
2. Develop A04 and A05 in parallel. A06 joins their evidence. Keep benchmark standards and sealed pools unchanged.
3. A07 can start after A04 using empty states for missing weakness data. A08 needs A06 and A09. Verify disabled scheduling, stop precedence and deduplication.
4. A10 joins the dashboard and controller. Run a dry run before the supervised pilot. The pilot tests operations within 500 games, 60 aggregate compute minutes and USD 0. It cannot establish independent validation. Return to the owner for the seven-day activation decision.

Require independent specification and implementation reviews, test-first changes and green Godot and Python suites. Only reviewed infrastructure-only PRs may merge autonomously after implementation approval. Close delivery tickets after verifying acceptance criteria. A major architecture change, a new evaluation standard, an increase in spending or limits, a playable-opponent merge, promotion, release or milestone advancement requires owner approval.

## Example published issue

### T07 · Cover a second threatened destination within four enemy replies

**Parent** · Competitive AI V1, milestone V1.2. **Blocked by** · T03 and T06.

**Outcome** · When a unit moves into range, the planner checks a plausible second firing destination even when the highest-ranked attacks all cover the same cell.

**Scope** · Compare one replacement rule against the unchanged selector behind an experimental setting. Fix the four own plans, the source pool, evaluator and work budget. Leave gameplay defaults and training unchanged.

**Acceptance criteria**

- [ ] A regression fixture contains two redundant attacks and a distinct legal attack on another plausible destination. The candidate retains the distinct threat without losing required retreat or objective coverage.
- [ ] If no valid replacement exists, the original choices remain intact.
- [ ] Score the same own plans against both reply sets. Never supply actual human orders to live choice generation.
- [ ] Report newly recognized dangers, newly missed dangers and simulation cost across the 35 diagnostic turns. Include at least one counterexample or explicitly state none were found.
- [ ] Run existing spread, retreat, intent and counter-conditioning tests. Save a comparison replay and link results for T09.

**Done** · The hypothesis is reproducibly tested. A negative result is acceptable and keeps the change disabled. No claim of improved match strength until full games.

## Later milestones

V2 and the first V3 experiments can overlap. Keep one frozen control throughout each comparison. Advance only components that improve decisions per budget. Promotion remains separate.

| Work | Depends on | Required evidence |
|---|---|---|
| [#159](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/159) Strategic search (#103) | [#157](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/157) for timed comparisons | Compare selective continuation and simultaneous tree search at equal time on the V2 tasks below. |
| [#160](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/160) Proposals (#104) | [#156](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/156) and bounded training approval | Generate four legal joint plans from training-only teacher plans. Value labels alone cannot teach proposals. Hold handwritten scoring fixed and measure near-oracle recall, severe misses, value gap and latency. |
| [#161](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/161) Ranking (#104) | [#156](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/156) and bounded training approval | In parallel with proposals, reuse the ranked value trainer and batched CPU runtime. Score siblings against common replies. Report held-out family ordering, selection when a good plan exists, export parity and failure on absent checkpoints. |
| [#162](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/162) Component comparison (#103, #104) | [#160](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/160), [#161](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/161) and verified timed adapter | Cross handwritten and learned proposals with handwritten and learned scoring on supported Balanced 4×4 settings. Verify each path and fail closed on missing models. Vanguard requires a separate adapter. Report paired full-game scores, caps, faction and family changes, simulations, depth, p95 and maximum latency. |

Time each cell before budgeting [#162](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/162). Four cells against one frozen reference across two seats and N openings cost 8N games before repeats. Predeclare N and report inconclusive if evidence falls short at the cap.

V3 continues with response prediction, successive self-play generations and opponent league validation. Compare epoch checkpoints on identical data within each generation. Track lineage and performance against fixed opponents across generations. Retain the strongest validated checkpoints and evaluate on unfamiliar openings before promotion review.

| Milestone | First demonstrable slice | Exit evidence |
|---|---|---|
| V2 Strategic | Choose between a profitable attack and preventing a command capture. Then add production timing, investment, scouting and longer plans. | Objective and economy gains on unfamiliar games with tactical skills retained. Compare selective search with simultaneous tree search. |
| V3 Learning | Let a shared model propose four plans while the handwritten evaluator stays fixed. Then test response prediction, value ranking and local CPU export separately. | Better coverage and match strength per unit of work, hidden-state isolation, export parity and fair teacher ablations. |
| V4 Adaptive | Test one calculated mixed strategy against a repeatable exploiter. Add within-match memory, beliefs and a trained opponent league. | Lower exploitability across held-out opponents, replayable choices, match reset and no private information leaks. |
| V5 Discovery | Run one bounded research cycle from a replay failure to a retained result and a human-readable report. | Reproducible strategy discoveries, independent checks, spend enforcement and safe stop/recovery. Human control over rules, promotion and releases. |

Human testing starts with the creator in V1. Plan a pilot with six experienced players, four unfamiliar openings each and both factions per opening (48 games against one frozen version). Use practice games, concealed labels, balanced side order and repeated encounters. Compare versions in a separate balanced study if needed. Report uncertainty by player. This pilot is a proposal, not a powered certification of parity.

## Original sequencing proposal and review boundaries

1. Approve the four checkpoints and ticket boundaries. T01, T04, T05 and T12 have no blockers. Prioritize the first three and start T12 when capacity opens.
2. Approve the testing boundaries in the [spec](competitive-ai-spec.md#testing-decisions). Prioritize observable gameplay, replay outcomes and end-to-end evidence.
3. Proposed statistical implementation for T19: use a fixed confirmation sample sized before dispatch from validation variance and cost. Bootstrap independent opening groups, retaining both sides and repeats together. Require the two-sided 95% lower endpoint above 50% and observed score at least 55%. If funds cannot support the planned sample, report inconclusive. Use the agreed safeguards in the [roadmap](../../AI_ROADMAP.md#promotion-gates).
4. Proposed V1 scope: support ordinary two-sided games first and keep multiplayer bots and neural deployment for follow-up integration. Verify all supported scenarios and use the creator's machine as the first CPU reference. Confirm the target hardware and scenario inventory before benchmarking.
5. Review progress at each checkpoint and return early for changes to scope, architecture, rules, evaluation standards, spending or release decisions.
