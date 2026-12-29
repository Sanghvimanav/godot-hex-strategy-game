# Experiment agent operations

## Authority

The following delegation applies only within an explicitly activated scope. The [supervised pilot](../ai/research-pilot.md) has ended. No campaign or schedule is active. The [implementation plan](../ai/implementation-plan.md) reserves playable changes, promotion and release for the owner.

The Experiment agent creates plans, starts measured runs, captures evidence, analyzes results, and finalizes Experiment records without human approval. It may start a linked follow-up when the completed evidence supplies a justified next question, and may continue until it judges that question answered, subject to the [approved compute and spending limits](../adr/0018-bound-autonomous-research.md). Its qualitative conclusion and reasoning are recorded.

The agent may change Challenger and training code when evidence justifies it. It cannot change game rules or the evaluation implementation, and it cannot promote a Challenger to the default opponent.

## Research cadence and budget

The design allows a nightly check for a justified question and follow-ups driven by completed evidence. A check may find nothing to run. For [V2 creator testing](../ai/v2-learning.md#creator-test), stop routine strength training after more than 75% outright AI wins in the completed series. Resume within an activated scope only for a measured regression after a gameplay change, a reproducible exploit found by the creator or an explicit creator request. Pause when the question is answered, a product decision is needed, or remaining capacity cannot cover the work. This cadence is separate from recovery scans.

Use local and included compute first. The planned ceiling is **USD 25 per month** in incremental research costs across simulation, training, evaluation and artifact retention. Record cost per simulated game, improvement per experiment and the measured bottleneck before proposing an increase. Only the user may change the ceiling. This design does not provision resources, authorize charges or activate a schedule.

### V1.4 operating limits

The active spending allowance is **USD 0 incremental**. The monthly planning ceiling grants no spending authority. Limit research to six hours of local compute and 10,000 simulated games per day, two concurrent Experiments and 60 minutes per Experiment. Stop at the first applicable limit. Review throughput after the first week of operation.

Within the approved architecture, the agent may change candidate generation, opponent predictions, position scoring, tactical coordination, search, retreat and defense on isolated branches. The owner controls major architecture changes, rules, balance, evaluation standards, spending, promotion and release. The [V2 training design](../ai/v2-learning.md#research-operations) requires separate activation.

### Selecting the next Experiment

Rank weaknesses by expected gains in playing strength, considering frequency, severity, reproducibility, breadth across scenarios and cost. Start with avoidable command captures, Terran positioning, second-turn predictions for both factions, retreat punishment, coordinated attacks and focus fire, then discovery of other weaknesses. Reorder as evidence changes.

After each result, record the hypothesis, change, baseline, measured gains and regressions, likely explanation and next question. Check previous results before repeating an idea. Revisit rejected approaches only with new evidence. Start a justified follow-up when capacity permits. Check nightly for open questions and stalled runs.

After three unsuccessful related Experiments, reassess the diagnosis. After five, try a materially different approach. After ten, pause that direction and document the blocker. Continue independent work. Escalate when progress requires a major architecture or milestone change.

### Evidence and reporting

Track [Challenger stages](../../CONTEXT.md#challenger-stages) separately from Experiment record status. Advance through validation automatically. Open a consolidated PR for validated improvements with benchmark comparisons, regression results and evidence links. Require explicit owner approval before merging changes affecting the playable opponent. Preserve the dedicated promotion review under [ADR 0005](../adr/0005-open-dedicated-review-for-promotion-evidence.md).

Maintain a local dashboard with strength over time, work queued, running and completed, strongest experimental opponent, faction, map and opponent breakdowns, gains, regressions, replay examples, compute consumption and human milestone evidence. Add training curves and checkpoint comparisons in V2. Summarize progress daily. Notify the owner immediately on qualification, a consequential decision or an unexpected blocking failure.

## Local execution plan

Under [ADR 0023](../adr/0023-separate-research-from-arena-execution.md), Codex proposes changes and reviews evidence. Python owns the queue, dispatch, accounting and recovery. Godot simulates matched games. Use the Mac for bulk runs and included GitHub Actions capacity for independent verification within the zero incremental spending limit.

Prefer idle and overnight time. Allow one simulation worker during active use and additional workers when idle within the concurrency limit. Sum local compute across workers. Pause heavy work on battery, allow normal sleep and reconcile pending work on return. Preserve completed games, detect abandoned workers and record failed attempts. Require an explicit controller retry decision and never silently repeat sealed evaluations.

Respond to completions and check for work every 30 minutes. Skip redundant analysis. Report daily at 08:00 Pacific and review direction and throughput weekly. Alert on serious regressions, qualification, consequential decisions and blockers. Scheduling requires a separate activation step.

Keep compact records and decisions in Git. Keep raw development traces, replays, logs and intermediate checkpoints locally for 30 days by default. Protect important evidence and retained checkpoints separately. Rebuild the SQLite index from durable records and queue history.

The read-only dashboard covers overview, live Arena and replay, Experiments, opponent league, weaknesses and resources. Track the original AI, Balanced, strongest research variant, aggressive, retreat and objective specialists, and historical versions. Show Elo-style ratings with uncertainty alongside direct scores and faction results. Keep human evidence separate and preserve the existing promotion gate. Add learning curves and checkpoint comparisons in V2.

## Completion trigger and recovery

ADR 0012 describes an automatic GitHub collector. The [V1.3 merge](https://github.com/Sanghvimanav/godot-hex-strategy-game/pull/129) shipped manual, read-only recovery on the default branch. It produces a review artifact. The research loop cannot rely on that workflow for automatic completion events or direct writes to main.

## Result of a completed Experiment

The agent can finalize a completed record, create an evidence-backed follow-up, retain or archive checkpoints under the checkpoint policy, and open a promotion review when the Promotion gate is met. It records a specific next question for unresolved evidence rather than calling it conclusive.


For each meaningful experiment, summarize the change, hypothesis, measured gain or regression, cost, emerging strategies, remaining failures and next decision. Link inspectable replays for significant discoveries, including suspected balance exploits. Keep the report tied to the Experiment record.

## Local research dashboard

Build a lightweight local view derived from Experiment records. Show the champion, Challengers, ratings and uncertainty, matchup matrix, training progress, faction and scenario results, emerging strategies and replay comparisons. Include active work, research costs, remaining monthly budget and recommended follow-ups. Keep sealed evaluation details out of routine development views.
