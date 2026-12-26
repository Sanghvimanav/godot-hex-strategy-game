# Local resource admission (#132)

This is a no-game Python interface. It simulates one worker per request using the
same private state directory and controller lock as #131. Use one shared directory
for all workers and keep it outside Git. The durable queue journal holds resource
events. Rebuilding a dashboard index cannot refund a reservation.

Each request names one Experiment and one unique worker attempt. Reserve the
worst-case whole seconds and game attempts **before** starting. Include failed
and interrupted games, setup and retry time, rounding seconds up. The trusted
caller supplies a verified integer zero for incremental USD. Unknown cost,
including an omitted estimate, cannot authorize work. This module does no
dispatch, billing, power management or game execution.

- `check(request)` returns a denial code or `None`. Only `reserve(request)`
  commits capacity. It checks again under the lock and raises `ValueError` on
  denial. Treat every exception, including a journal or storage error, as a
  denial. Never infer success from an earlier preview.
- `report()` shows Pacific calendar day, aggregate worker seconds, game attempts
  and incremental USD. Each has used, reserved and remaining totals.
- `finish(attempt, seconds=..., games=..., failed=...)` records verified actual
  totals once and releases only the unused balance. Each retry needs a fresh ID.
  Unknown usage stays reserved. After interruption, establish that the worker
  has stopped and verify its usage before settling.
- The daily caps are 21,600 worker seconds and 10,000 game attempts. At most two
  distinct Experiments can hold reservations. The Experiment hour is interpreted
  conservatively as 3,600 aggregate worker seconds across all days and attempts.
  Requests must fit before Pacific midnight. Split work at the boundary and
  reconcile outstanding prior-day reservations before new work. A late
  settlement charges the original day and assumes work stopped by its deadline.
