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

## Checking safety

Supply a fresh `Conditions` sample via `probe` for every check, reservation and
worker poll. The probe runs outside the journal lock, with a one-second
deadline for a fresh sample. Give the adapter its own I/O timeout because a
timed-out daemon thread may continue until the adapter returns. The controller
checks mode and lease time under the lock after sampling. A missing or non-boolean reading, storage warning or failed usage
verification pauses the controller. Three consecutive infrastructure failures
(`failed=True`, unrelated to game losses) also pause it. Explicit resume clears
the failure streak. Sleep and battery temporarily block compute. During active
use, only the oldest open worker can proceed. The caller is responsible for
sampling storage headroom and machine state. The tests supply simulated samples.

Before each game and during work call `poll(attempt, games=attempts_so_far)`.
The journal retains the highest reported count, including a poll at the cap.
A smaller count in a poll or settlement pauses admission and keeps the reservation.
Yield on any reason or exception. Workers must enforce their own hard timeout
from reservation, including time asleep. A poll grants no extension, even after
explicit resume. Expired reservations block new work until reconciled. The
controller's stop command prevents new reservations and blocks existing workers
on their next poll. Accounting remains available while stopped or paused. Only
an explicit controller resume lifts either restriction. Check and poll may
persist safety pauses even when they do not reserve capacity.

## No-game example

Run from the repository root with Python 3.9+ and the system time zone database.

```sh
PYTHONPATH=hex-strategy-game/tools python3 -B - <<'PY'
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from research_resources import Admission, Conditions, Request

with TemporaryDirectory() as root:
    book = Admission(Path(root), probe=lambda: Conditions(
        awake=True, on_battery=False, idle=True, storage_safe=True),
        clock=lambda: datetime(2026, 12, 25, 20, tzinfo=timezone.utc))
    request = Request("demo", "worker-1", seconds=120, games=16, incremental_usd=0)
    assert book.check(request) is None
    book.reserve(request)
    print(book.report())
    assert book.poll("worker-1", games=0) is None
    book.finish("worker-1", seconds=40, games=6)
    print(book.report())
PY
```

This independent simulation does not require a queued plan or running controller.
A future dispatcher must additionally check plan identity, tighter budgets and
stopping points, provide trustworthy readings and interrupt real processes.
