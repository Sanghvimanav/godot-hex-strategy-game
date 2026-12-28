# V1.4A · Autonomous AI Research

## Problem statement

Each manual batch can expose a weakness without establishing whether a change helps on fresh openings. A long run can also lose evidence, repeat work after interruption or consume the next day's capacity. The owner needs a reproducible research history, a reliable stop control and an opponent whose behavior changes only after review.

## Solution

Build a bounded research loop alongside V1.4 under Competitive AI #101 and Tactical #102. Codex diagnoses weaknesses, changes isolated Challengers and interprets results. A Python controller enforces limits and coordinates Godot simulations. Make one complete cycle inspectable from a local command line before scheduling it. See the [controller](research-controller.md) and [supervised pilot results](research-pilot.md) for implementation evidence. The [campaign](research-campaign.md) remains inactive.

## User stories

1. As a researcher, I want to queue a hypothesis against frozen code and opponents so I can reproduce a comparison.
2. As an operator, I want to preview cost and capacity before dispatch so a plan can be rejected safely.
3. As an operator, I want one shared budget across workers so concurrent runs cannot overspend.
4. As a player, I want heavy work to yield on battery and during active use so the game and Mac remain usable.
5. As an operator, I want pause, stop and explicit resume to survive restart so an unattended check cannot override my decision.
6. As a researcher, I want to keep completed games through interruption so retries preserve the original evidence.
7. As a researcher, I want matched openings and both factions so side advantage cannot masquerade as progress.
8. As a researcher, I want historical comparisons with uncertainty so I can detect forgotten skills.
9. As a designer, I want new losses linked to replays so I can distinguish a trade-off from a critical failure.
10. As a researcher, I want negative findings and prior attempts preserved so rejected ideas need new evidence.
11. As a reviewer, I want the next experiment justified by a measured result so the agent can change direction at a plateau.
12. As an owner, I want a read-only dashboard, daily report and urgent alerts so I can oversee the work without watching every game.
13. As a reviewer, I want validated improvements submitted with regressions and rollback evidence so a research win cannot silently change gameplay.
14. As a player, I want fair information, legal actions and bounded latency maintained while the opponent evolves.
15. As an owner, I want the campaign to stop after seven days so I can decide what follows.

## Implementation decisions

### Authority and isolation

Start from verified GitHub main in an isolated integration worktree. Pin a separate revision per experiment and use one worktree per concurrent code change. Keep the Balanced default and local V1.4 research separate. The agent may change experimental candidate generation, forecasts, evaluation of positions, coordination, defense and search within the approved architecture. It may file scoped issues and PRs, reject candidates and retain research branches. Only reviewed, green infrastructure-only PRs qualify for autonomous merge after implementation is authorized.

Owner decisions include changes affecting the playable opponent, rules, balance, evaluation standards, architecture outside the design, spending or limits, milestone advancement, campaign activation, promotion and release. Preserve the independent duties of #125–128. No autonomous access to sealed confirmation.

### Execution and evidence

Expose status, queue, start, pause, resume, stop, report, leaderboard and replay through one controller. A persistent emergency stop takes precedence over schedules. Pause automatically on unreliable accounting, insufficient storage or repeated infrastructure failures. Retain completed games and attempt identities. Never silently retry sealed work.

Reuse the Arena runner, record and evidence contracts, comparison reports and dashboard. Coordinate with #90–100 on lineage, binding, consolidation and recovery. Local orchestration must work without automated GitHub writes. Keep versioned records and compact manifests in Git, durable queue history outside a rebuildable SQLite index and private traces locally. Ordinary development artifacts default to 30 days. Protect retained checkpoints and important evidence. No human traces in public evidence.

Use the Mac for bulk work and included GitHub capacity for independent verification only when cost permits. Prefer idle and overnight time, allow one simulation worker during active use, pause heavy work on battery and respect sleep. Reconcile work on return. Limit daily totals across workers to six local compute hours and 10,000 games, with two concurrent Experiments, 60 minutes per Experiment and USD 0 incremental spend. Stop at the first applicable limit.

### Research protocol

Predeclare observation, hypothesis, controlled change, code, rules, opponents, pools, budgets, metrics, failure criteria and stopping points. Freeze the comparison before play. Score wins, draws and losses as 1, ½ and 0. Report unresolved games separately with sensitivity to scoring caps as losses. Pair factions, group repeats by opening, report uncertainty and preserve independent validation, sealed and human pools. Never train on evaluation or inspected human games.

Start with 16–32 smoke games, 64–128 development games, 256–512 screening games and 1,000–2,000 validation games, calibrated before each plan. Respect feasibility limits and mark insufficient evidence inconclusive. Select one development winner before independent validation. Retire inspected validation cases used for tuning into development. Confirmation is a separate predeclared statistical decision under #127.

Balance factions and families. Freeze opponent versions, identify duplicates and record research weights of 30% champion, 20% strongest research, 25% specialists, 15% historical and 10% diverse. Use Elo-style ratings with uncertainty for context. Direct champion qualification remains separate. The initial worthwhile gain is two percentage points. Allow targeted and efficiency exceptions declared in advance. Prioritize validation at five points and independently verify unusually large gains of ten points or more.

Reject illegal play and hidden-information leaks. Replay every new loss. Block advancement for new critical failures or material latency regressions. Investigate faction or family declines over five percentage points and document smaller trade-offs. Distinguish Experimental, Promising, Validated and Promotion-ready. Preserve the full-game gate including 55% champion score, 95% lower bound above 50%, at least 80% decisive full-game resolution, transfer, league safety, tactical retention and fair turn budgets. Human strength requires independent human evidence.

### Campaign and reporting

Prioritize preventable command captures, Terran positioning, both sides’ forecasts, retreat punishment, focus fire and exploit discovery. Rank by impact, frequency, severity, reproducibility, breadth and cost. Start with scripted specialists. Target 40% known weaknesses, 20% exploration, 20% validation, 10% exploit discovery and 10% regression and performance. Flex within both daily caps. Link follow-ups to results. Reassess after three unsuccessful related experiments, change approach after five and pause that direction after ten.

Plan completion-driven analysis with 30-minute checks, nightly recovery review, a daily 08:00 Pacific summary and weekly review. Skip idle analysis. Alert on serious regression, qualification, blockers or owner decisions. The local read-only dashboard covers overview, live Arena and replays, history, league, weaknesses and resources. Show actual capability measures and label missing human evidence.

### Operational follow-up from #194

- Extend the read-only dashboard from #138 with a timestamped view of the integration revision, champion, retained Challengers, last verified run, pending games, unanswered questions and admission blockers. Show power, resources, approval scope and separate controller, campaign and check-in states. Mark stale or unknown values explicitly. Reading status must never activate work.
- Where weekly metering applies, preserve prior readings and distinguish a normal reset from a conflicting reset date or a decrease within the same window. Test that unresolved discrepancies block admission and that a scoped owner exception expires without carrying into a later run. Do not reset ledgers.
- Link the status command from the AI navigation guide. Reuse the recovery inventory in #197 and supervised reports in #198. Test with synthetic records and keep private evidence local.

See [read-only research status](research-status.md).

## Testing decisions

Use test-first development through public controller behavior, existing Godot Arena games, replay and record verification. Check observable results against known comparisons. Exercise concurrent budget reservation, interruption, duplicate notifications, recovery, sleep, stop across restart, invalid inputs, retention and privacy. Require structured diagnostics, independent specification and implementation reviews, and passing Godot and Python regression suites. Keep automated tests isolated from real schedules, charges and promotion data.

## Out of scope

No campaign launch from ticket publication. No gameplay default changes, authority to change standards or automatic promotion. V2 prepares training inputs and throughput measurements. V3 adds continuous self-play training, epoch comparisons, generation and checkpoint selection and an opponent league. V4 expands adaptation and learned exploiters. V5 extends discovery.

## Further notes

Start with a no-game dry run. Then demonstrate a supervised pilot of at most 500 games, 60 aggregate compute minutes and USD 0 including an interruption and recovery. Review pilot evidence before a separate owner activation decision. The seven-day campaign stops automatically at its end or earlier safety limits. Its theoretical ceilings are 42 compute hours and 70,000 games. Report actual strength, negative results, discoveries, failures, cost, remaining weaknesses and recommendations. An honest negative result is acceptable. Do not extend the campaign automatically.
