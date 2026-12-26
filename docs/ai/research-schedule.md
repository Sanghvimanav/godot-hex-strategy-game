# Research schedule simulation

Scheduling is disabled. No daemon, wake request, delivery service, Actions
workflow or write to GitHub is installed. The local demo creates and removes
a private temporary queue. Its throughput figures are synthetic. It launches
zero games and sends no messages.

```sh
python3 hex-strategy-game/tools/research_schedule.py demo
python3 -m unittest ml.tests.test_research_schedule
```

The demo shows a completion, a failed receipt, a daily report, a missed
nightly check and a weekly review at expiry. Alerts marked `example` illustrate
the rendering of hypothetical decisions. They are never recorded as evidence.

## Controller contract

Use `Controller.new_simulation(fresh_path)` inside a temporary directory. This
requires a new directory and records its simulation role in the queue journal.
Reopen that same path with `Controller(path)`. A simulation refuses execution.
Ordinary research directories refuse simulated checks. Without an explicit
simulation start, `controller.schedule(now)` returns disabled.

Start the fixture with `controller.start(reason)`. Call
`controller.schedule(now, simulation_start=start, conditions=sample)` on a
synthetic completion, decision, wake or periodic tick. Both times must carry
a UTC offset. Pass `research_resources.Conditions` for the synthetic machine
state. Use the same start throughout. The first committed check freezes the
seven-day deadline. Until then, admission refuses reservations. Checks earlier than the last committed check fail closed.
Check time is stored as `checked` in UTC. Journal `at` is the write timestamp.

The controller serializes checks with reservations, worker settlement and
[iteration decisions](research-iteration.md). It consumes successful `finish`
events once per attempt and reads the immutable `iteration` events for
regressions, blockers, qualification and owner review. A completion report
requests analysis. It never runs a game, creates a review or authorizes work.
A manual stop, pause, unsafe conditions, battery, sleep, stale worker or
exhausted budget defers completion analysis. Lightweight safety reporting
continues. Checks never resume work or retry an attempt.

* Every 30 elapsed minutes from the start, one check can record the current
  slot. Overlapping notifications can pick up new events in the same slot.
  Unchanged slots produce no duplicate analysis.
* Review stalled work at Pacific midnight. Report at 08:00 America/Los_Angeles,
  including across daylight-saving changes. After sleep, each overdue report
  type covers all events since its last report in one update. There is no
  backlog of missed launches.
* At seven elapsed days, stop permanently and summarize settled games,
  compute seconds, failures and outcomes with the latest next action per
  direction. Open reservations remain separate in the capacity report.
  Seven-day totals stay within 70,000 games and 42 hours even when eight
  Pacific dates overlap. Earlier controller limits remain in effect.

On wake, provide verified worker inventory and receipts through
[recovery](research-recovery.md). The check reviews recorded interruptions,
unaccounted assignments and expired reservations. It cannot infer a dead
worker from a sleeping Mac. Reconcile stale attempts explicitly before
considering any retry. Never silently replay sealed work.

Inspect `controller.status()["pending"]` after restart. Each local report has
a stable ID within its queue. Simulate a failed receipt with
`controller.delivery(report_id, success=False)`. The ID remains pending and
appears in `delivery_failures`. A successful receipt removes both flags.
An interrupted reader can retry using that ID. Rebuilding SQLite changes
neither the receipts nor the reports. Keep queue contents private.

## Future owner activation

Activation requires a separate reviewed change and owner approval after the
supervised pilot. There is no enable switch here. Bind a trusted local clock,
machine probes and a fixed owner-approved campaign window to a fresh
production journal. Keep the simulation guard on caller-supplied dates.
Feed the same check logic from committed completion and iteration events,
local 30-minute checks, Pacific report times and the first wake after sleep.
Check the deadline during admission and worker polling even if a timer is
missed. Keep dispatch behind shared resource admission, separate from
reporting. Connect only an approved delivery adapter using the pending ID
for idempotency. Preserve manual emergency stop and the independent promotion
decision. Manual V1.3 recovery remains read-only.
