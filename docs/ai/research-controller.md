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

`queue.json` contains the versioned checksummed event history. Each command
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
