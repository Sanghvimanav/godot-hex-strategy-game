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
