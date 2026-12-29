# Local research controller

Use Python 3.9+ on macOS or Linux. The example uses synthetic revisions and a
synthetic source ID. This entire walkthrough launches zero games, schedules
nothing, spends nothing and changes no GitHub binding or canonical record.

```sh
tool=hex-strategy-game/tools/research_controller.py
plan=docs/ai/research-plan.json
root=$(mktemp -d)
python3 "$tool" --root "$root" dry-run "$plan"
python3 "$tool" --root "$root" queue "$plan" --reason "Review command defense"
python3 "$tool" --root "$root" start --reason "Inspect fixture"
python3 "$tool" --root "$root" pause --reason "Operator break"
python3 "$tool" --root "$root" resume --reason "Operator returned"
python3 "$tool" --root "$root" stop --reason "End demonstration"
python3 "$tool" --root "$root" rebuild
python3 "$tool" --root "$root" status
python3 -m unittest ml.tests.test_research_controller
```

For persistent use, choose one stable private local directory outside Git and
share that exact path across workers. A new directory creates independent state.
Keep status output private. Back up the entire directory while quiescent.

## Plan and result

Copy [the JSON example](research-plan.json). Embed a fresh planned version 1
Experiment record with no measurements. Use the record ID for idempotency. Changed inputs need a new ID.
The frozen Challenger and control revisions require full Git SHAs. Pin each
opponent as `name@git:<full SHA>` using a lowercase alphanumeric name with
optional internal underscores or hyphens. Select one evaluation dataset
matching the fixture source. Use
`development` for familiar evaluation or `validation` for unfamiliar evaluation.
Exclude training, human and sealed work. Declare observation, metric, success,
failure, retry policy and increasing even game counts ending at the game cap.
The integer seconds cap covers aggregate worker time. Estimate aggregate compute
seconds per game from prior calibration. At 45 seconds per game, 16 games
estimate 720 seconds against a 900-second limit, with zero incremental USD.

Dry-run checks plan consistency only and leaves the directory untouched. It
does not reserve resources, check current headroom, verify revision availability
or inspect private pool contents. Before dispatch, verify frozen inputs and
[evidence pools](evidence-pools.md) and obtain shared admission. Start changes
the operator mode only. Pause and emergency stop persist until explicit resume,
which restores running or idle. A stopped controller still accepts evidence.
Valid commands return JSON. Rejected transitions and invalid plans exit nonzero.

## Persistence and extensions

`queue.json` contains the versioned checksummed event history. Each write
holds an exclusive advisory lock on `queue.lock`, then publishes changes via a
synced temporary file and atomic replacement. Keep the lock file, which marks
initialization. On corruption or a missing journal restore a known good backup
and reconcile outstanding attempts before resuming. Checksums detect accidental
damage only. `rebuild` replaces the disposable SQLite snapshot with experiments
and ordered events. Status always replays history, including reasons, attempt
IDs and compact evidence references. Canonical measured facts remain in
versioned Experiment records. Keep raw traces outside the journal.

Python callers use `Controller(root).link_evidence(experiment_id, attempt_id,
reference, reason)` for compact manifest links. Trusted accounting and recovery
extensions use `with controller.locked_status() as state` to read and append in
one transaction. Use `state.pause(reason)`, `state.append("reserve"|"usage"|"finish",
reason, **details)` or `state.record_recovery(...)`. Avoid nested controller
calls and direct edits. Changes commit only on normal exit. Recovery must
reconcile outstanding games before requesting a retry. The controller checks
mode, plan permission and attempt identity before advancing the attempt.

## Optional weekly usage readings

Only use this on a queue subject to weekly metering. The first reading enables
the check for that queue. Record a nonnegative integer cumulative usage in
consistent units and the next reset instant with an explicit UTC offset. Use
the same trusted private root for every worker. No provider is contacted.

```sh
python3 "$tool" --root "$root" meter 80 --reset-at "$reset" --reason "Checked provider"
python3 "$tool" --root "$root" meter 81 --reset-at "$reset" --reconcile --reason "Verified correction"
```

The first reset must fall within seven days. Later resets follow fixed
seven-day UTC windows from that instant. At a boundary, a fresh reading is
required and usage may decrease. A changed reset within a window, an
unexpected next reset or a decrease within the same window blocks checks,
reservations and worker polls. Inspect the returned JSON blocker even after
a successful write. All readings remain in the journal. A consistent reading
alone leaves a discrepancy open. Use `--reconcile` only after verification
and provide a reading consistent with the last accepted readings. Weekly
resets never clear resource charges or reservations.

Only with an explicit owner decision, record one exception using
`approve-meter ATTEMPT_ID --expires-at TIMESTAMP --reason REFERENCE`.
The private operator records that decision locally. The controller does
not authenticate the owner. The exception covers only the named queued,
unreserved attempt and the current discrepancy. It ends at the specified
instant (at latest the trusted reset), on settlement, on a new reading or
when replaced. Admission records observed expiry so rolling the clock back
after that check cannot revive it. Read-only views never write expiry.
Power, controller mode, spending and all other limits still apply.

## Supervised local Arena (#133)

Execution is a separate, explicit action. No scheduling, campaign, network
submission or live opponent change occurs. Use a mode-0700 local root outside
Git. Share the same root for all workers. Only run trusted reviewed commits
and a trusted Godot 4.6 executable. Git snapshots provide reproducibility,
not a security sandbox. The macOS CLI checks AC power using pmset, keeps at
least 1 GiB free and conservatively assumes active use (one worker). Missing
machine information pauses admission. Tests supply synthetic machine readings.

The synthetic plan above is for queue testing only. For supervised head-to-head
development, use a fresh unbound planned record with the following conditions.

* Select development/familiar_evaluation. Both fixture_or_seed_source and
  source_id must name balanced-seven or arena-v4-other-public-openings. Set
  frozen_conditions.seeds to a unique nonempty subset of that registered
  public dataset. Count two games per seed. No new, training, validation,
  human or sealed pools are read by this adapter.
* Use a single final stop point, allow_retry false and one local worker.
  Set decision_time_budget_ms to 5000, the observed latency target for
  fixed-work search. Include import time in the compute budget.
* Pin control_revision as git: plus a full SHA containing the single-game
  Arena runner that records replay termination reasons. Use its bare SHA for rules_version. Pin code_revision as
  git: plus the Challenger SHA. The project trees must match except for
  pure_state_opponent_response_search.gd and pure_state_evaluator.gd under
  src/simulation. The runner extracts the control project and loads the
  trial search through a separate GameplayAI preload graph for its seat.
* Use handwritten_arena.identity(profile) for handwritten_evaluator and
  challenger. A profile has name, own and replies (1 through 8), and optional
  boolean flags joint_edits, selective_depth and distinct_threats. Use distinct
  names and identical own, replies and selective_depth limits. Actual
  simulations and latency can vary. Set opponents to the single
  control name followed by @ and control_revision.

After checking the no-game preview, queuing and starting, the explicit commands
for an authorized experiment are

```sh
python3 "$tool" --root "$root" execute "$experiment_id" --godot "$GODOT"
python3 "$tool" --root "$root" report "$experiment_id"
python3 "$tool" --root "$root" replay "$experiment_id" "$game_id"
```

Each Godot process plays one game and verifies its orders through the canonical
rollout, including winner and termination reason. A separate supervisor
kills Godot at the deadline or when the controller exits. If the controller
crashes, reconcile outstanding reservations before resuming. A game launch
consumes one slot even if interrupted. Elapsed worker seconds round up for
accounting. The evaluation cycle starts at execution after reservation.

Report returns verified receipts while settlement is pending. A failed or
stopped attempt is invalidated at settlement and retains those receipts.
Only successful settlement exposes the completed diagnostic record and
manifest digest. Scores exclude unresolved games. The separate cap-as-loss
score includes every game and reports a descriptive standard error across
opening means (both factions together). One opening is insufficient to
estimate that error. Replay verifies the private artifact digest and returns
recorded orders without another simulation. Keep replay output local.
The linked compact manifest is stored under artifacts/ATTEMPT/DIGEST. Review
the versioned record and compact evidence for consolidation before releasing
development traces through [recovery](research-recovery.md). No automatic
retry, trace deletion, Git commit or promotion follows execution.

Run the isolated test with GODOT set to the executable. It creates a temporary
local Git clone and marks only the trial search diagnostics to prove faction
isolation. It compares two runs on public seed 17539. These synthetic results
are discarded and cannot establish strength.

```sh
GODOT=/Applications/Godot.app/Contents/MacOS/Godot python3 -m unittest discover -s ml/tests -p test_research_execution.py
```

See [research schedule simulation](research-schedule.md) for the disabled local checks and report demo.

## V2 bounded local work

The Python 3.11 adapter `research_learning.Training` reserves and accounts for
a single worker. It never launches a process or enables a schedule. The V1
queue and a running controller grant no V2 permission. Use only after explicit
owner approval. Keep the same trusted private root outside Git across workers
and restarts. The operator records the decision locally. The adapter does not
authenticate the owner.

For a bounded one-off, use one fresh planned Experiment record per phase. Begin
with the record shape in [the example](research-plan.json). Pin actual code,
rules, Challenger, control, sources and execution limits. Set local worker count
to one. Add these fields to `frozen_conditions` before freezing.

- `generation` is a positive integer.
- `phase` is `calibration`, `training` or `comparison`.
- `budget` contains positive integer `games` and `compute_seconds` for the
  entire record including interrupted attempts. For example the calibration
  allowance of four games and ten minutes uses
  `{"games":4,"compute_seconds":600}`. Never enlarge a cap on resume.
- Include one evaluation fixture. Training also requires separate training
  sources in both `data_sources` and `pipeline.training_source_ids`. Other
  phases use an empty training source list. Use `familiar_evaluation` for
  development or `unfamiliar_evaluation` for validation.

The private root's `v2-approval.json` must contain `scope` equal to
`v2-training`, an offset-aware ISO `expires_at`, `records` holding exactly the
approved planned records and a `registry` accepted by
`experiment_records.check_pools`. Its `datasets` array lists additional
`source_id`, `pool`, `seeds` entries. Use `pool` of `development` and
`training: true` for training only. Remove the approval to revoke. Stop or
pause the controller to block all work. Settlement remains available.

With the controller explicitly started, import from `hex-strategy-game/tools`.
The local probe requires AC power and conservatively admits one worker.
Reserve **before** launching work. Supply remaining caps for a resume.

```python
from research_execution import local_conditions
from research_learning import Training
from research_resources import Request

worker = Training(root, probe=lambda: local_conditions(root))
request = Request(record["experiment_id"], unique_attempt_id, seconds_cap, games_cap, 0)
worker.dispatch(record, request, resume_from=None)
```

Use the existing supervisor and a monotonic deadline with termination margin.
Call `worker.poll(unique_attempt_id, games=launched)` before work, during
execution and at game launch. Stop on any reason. At the final launch
`attempt_games` means no further launches. Always account for that last game
and preserve its deadline. Count interrupted launches. In a finally block,
call `worker.settle(unique_attempt_id, seconds=rounded_up_worker_seconds,
games=launched, checkpoint=digest, interrupted=failed)`. Charge at least one
second. Keep the checkpoint bytes at `checkpoints/<lowercase SHA-256>` under
the private root. Training requires a checkpoint. Calibration can use
`checkpoint=None`. For comparison freeze the lowercase SHA-256 in the challenger's
`model_or_checkpoint` and settle with the digest actually played. Missing
or mismatched weights count as interrupted work.

After a crash, reconcile outstanding usage and settle the interrupted attempt
before another dispatch. Unsettled reservations remain charged against capacity.
Resume only the identical plan using a new attempt ID and `resume_from=digest`
for the last interrupted checkpoint. Training can request zero games on
resume to finish computation only. Poll and settle with zero launches.
Verify model compatibility and restore the
saved worker state before continuing. The adapter checks file integrity only.
Rebuilding SQLite does not change reservations, cumulative usage or identity.

### Learning dashboard

In Experiments, one row per record combines all attempts. Settled charges are
separate from the open reservations in Resources. For measured results place
the corresponding in-progress or completed Experiment record in
`records/<experiment_id>.json` in the private root. Keep its frozen conditions
and sources unchanged. Include `raw_metrics.learning` in a measurement with
`checkpoint` equal to the settled digest. Optional fields are `rows`,
`sentinel_score`, `matched_control_score` (both fractions), `retention`
(`active` or `archived`), `validated` (boolean) and `replay_sha256` for a local
example. The digest identifies the private replay. The viewer does not serve
raw checkpoint or replay files. Only completed, active, verified validation
versions marked validated are ranked. This conveys no promotion decision.

Put independent creator results in `raw_metrics.creator` with `checkpoint`,
`ai_wins` and `total_games`. Include draws and unresolved games in that total.
Use the latest matching aggregate for each series. Missing or unverifiable
measurements remain unknown. Never include private orders or identifying data.

Exercise this workflow without live work with
`python3.11 -m unittest ml.tests.test_research_learning`.

#### Compare two versions

Open **Experiments → Compare versions** on the local viewer. Pick a reference
and a comparison. The fragment `#experiments/exp-a/exp-b` restores the pair.
Each question link selects its record as the reference. The report is rebuilt
on refresh from the same private journal, verified checkpoint and versioned
record as the training table. Keep summaries local. A replay SHA-256 identifies
a private example without serving its contents.

Before measurement include this optional object under
`frozen_conditions.representation`. The following values are synthetic.

```json
{
  "question_id": "R04", "family": "C1", "design_parent": "C0",
  "weight_parent": null, "parameters": 32000, "features": ["hex", "coverage"],
  "history": 0, "objective": "imitation", "dataset": "fixture-v1", "split": "dev-v1",
  "optimizer": "adam", "schedule": "3 epochs", "runtime": "cpu", "search": "two-pass"
}
```

Use an explicit null for fresh weights or the exact parent SHA-256 for inherited
weights. Omission leaves ancestry unknown. A recovery checkpoint belongs to the
same run. It never changes design or weight ancestry. Use stable identifiers
for the ordered dataset, split and search settings. Save the full effective
settings and seeds in frozen conditions. The dashboard compares fingerprints
of the seed list and evaluator. Review the frozen records for additional
controls before drawing conclusions.

Extend the latest matching `raw_metrics.learning` aggregate as needed. Use
`distinct_rows`, `curve` (an array of epoch and loss objects), `interval`
(lower and upper Sentinel score fractions), and numeric maps `tactics` and
`latency_ms` keyed by lowercase metric names. Include units in metric names
where needed. Record the uncertainty method in the Experiment. The viewer
does not infer estimates from game counts.

Append dated entries to the record's optional `question_history` array, e.g.
`{"date":"2026-12-25","status":"Inconclusive","reason":"Wide interval","next_action":"Review paired openings"}`.
Use the [tracker](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/225)
statuses. Name a replacement ID in the next action when superseding a question.
Question decisions are independent of record lifecycle and promotion.
Keep only shareable descriptions in these fields and in the hypothesis,
controlled change, interpretation and next decision. The summary exports
these fields for comparison records. Missing, stale or unverifiable reports
do not erase settled usage.

## Issue commands for V2 local work (#279)

Use the question tracker [#225](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/225)
to interpret a decision alongside the measured record, as in the
[#226 comparison](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/226).
The issue number selects a reviewed local plan. No command contacts GitHub.
The examples use synthetic issue data. Exercise all five commands without
launching workers or using a live controller with
`python3.11 -m unittest ml.tests.test_experiment_cli`.

Keep exactly one active `plans/226-v1.json` under the shared private root.
Use the planned **record** described under V2 bounded local work, without
the queue wrapper. Freeze a full `git:` commit, generation, phase and budget
(games and compute_seconds). Add this object as `frozen_conditions.issue_plan`.

```json
{
  "issue": 226,
  "version": 1,
  "recipe": "diagnostic-v1",
  "registry": {"datasets": [
    {"source_id": "defense-dev-v1", "pool": "development", "seeds": [920012]}
  ]},
  "inputs": {
    "defense-dev-v1": "50d858e0985ecc7f60418aaf0cc5ab587f42c2570a884095a9e8ccacd0f6545c"
  }
}
```

This calibration example uses the SHA-256 of the bytes `example`. Place each
input at `inputs/<digest>`. Declare every source and split in data_sources and
the matching dedicated datasets here. Keep seeds disjoint. Use shareable
recipe and dataset names and development or validation fixtures only.
An optional frozen seeds array must equal the evaluation fixture's seeds.
Keep human and sealed evidence out. Archive old plans outside plans/ and
increment the version and change the Experiment ID for changed conditions.
Duplicate JSON keys at any depth invalidate plans and approvals.

For a **training** issue, use the C0 registry version (currently `c0-v1`)
as `recipe` and embed the complete output of `learning_plan.py` as
`issue_plan.snapshot`. The controller checks the registered version, settings,
overrides, sources, digest and exact commit before admission. Include exactly
one dedicated training source and one evaluation fixture. Their distinct
input digests must match the snapshot request's `data_sha256` (training rows)
and `split_sha256` (the pair `[allocation, held]`), respectively. Store each
as the UTF-8 bytes of Python's `json.dumps(value, sort_keys=True, allow_nan=False)`
without a trailing newline. The plan view shows resolved settings including
initialization and sampler seeds. A change in the recommended version leaves
the original pin valid while its registry entry remains unchanged.

```sh
scripts/ai experiment plan --issue 226 --root "$root"
scripts/ai experiment validate --issue 226 --root "$root"
scripts/ai experiment status --issue 226 --root "$root"
scripts/ai experiment report --issue 226 --root "$root"
```

These commands read local files only. Validation checks plan compatibility,
input digests, revision availability and comparison checkpoint integrity.
It grants no authority. Status and report reconstruct progress from the
journal and include the latest verified comparison decision when available.
Seconds cover settled attempts. Games include observed launches. Inspect the
private record for the reasoning and next experiment. Keep the original
plan available to read its report after restart.

Only after separate approval and with a worker ready, use
`scripts/ai experiment run --issue 226 --root "$root"`. The running
controller must have an unexpired private `v2-approval.json` covering the
entire request, scope `v2-training`, the exact record in records and the
same registry. The command calls Training.dispatch once for the full limits
at zero incremental USD. A successful reservation returns the attempt ID
for the supervised worker to poll and settle. No worker starts automatically.
An outstanding reservation consumes capacity. Reconcile interruptions through
the existing recovery procedure. Repeating run cannot retry a failed attempt.

Exit 0 means the requested view, validation or reservation succeeded.
A view can describe missing inputs or an interrupted run. Exit 1 indicates
an invalid or ambiguous plan, unavailable required inputs during validation
or dispatch, unreadable state or rejected admission. Exit 2 indicates CLI
usage errors. The separate `experiment validate PLAN` Godot preflight and
`experiment audit` commands remain available.
