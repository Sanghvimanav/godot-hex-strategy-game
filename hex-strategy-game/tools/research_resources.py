"""Local no-game resource admission for simulated research workers."""

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from research_controller import Controller

PACIFIC = ZoneInfo("America/Los_Angeles")


@dataclass(frozen=True)
class Conditions:
    awake: bool
    on_battery: bool
    idle: bool
    storage_safe: bool


@dataclass(frozen=True)
class Request:
    experiment: str
    attempt: str
    seconds: int
    games: int
    incremental_usd: int

    def invalid_reason(self):
        if type(self.incremental_usd) is not int or self.incremental_usd != 0:
            return "unverified_cost"
        if not all(type(x) is int and x > 0 for x in (self.seconds, self.games)):
            return "invalid_budget"
        if not all(isinstance(x, str) and x.strip() == x and x for x in (self.experiment, self.attempt)):
            return "invalid_id"
        return None


def _valid_usage(row, seconds, games, failed):
    return (type(failed) is bool and type(seconds) is int and 0 < seconds <= row["seconds"]
            and type(games) is int and 0 <= games <= row["games"])


def _capacity(rows, key, limit):
    reserved = sum(row[key] for row in rows if "failed" not in row)
    used = sum(row[key] for row in rows if "failed" in row)
    return dict(used=used, reserved=reserved, remaining=limit - used - reserved)


class _Ledger:
    def __init__(self, events, now):
        if not isinstance(now, datetime) or now.utcoffset() is None:
            raise ValueError("unverified_clock")
        self.now = now.astimezone(timezone.utc)
        self.day = self.now.astimezone(PACIFIC).date().isoformat()
        self.rows = {}
        self.failures = 0
        for event in events:
            if event["action"] == "reserve":
                request = Request(event["experiment"], event["attempt"], event["seconds"],
                                  event["games"], event["incremental_usd"])
                since = datetime.fromisoformat(event["since"])
                if (request.invalid_reason() or request.attempt in self.rows
                        or since.utcoffset() is None
                        or event["day"] != since.astimezone(PACIFIC).date().isoformat()):
                    raise ValueError("invalid_accounting")
                self.rows[request.attempt] = event.copy()
            elif event["action"] == "finish":
                row = self.rows.get(event["attempt"])
                if not row or "failed" in row or not _valid_usage(
                        row, event["seconds"], event["games"], event["failed"]):
                    raise ValueError("invalid_accounting")
                row.update(seconds=event["seconds"], games=event["games"], failed=event["failed"])
                self.failures = self.failures + 1 if event["failed"] else 0
            elif event["action"] == "resume":
                self.failures = 0
        self.open = [r for r in self.rows.values() if "failed" not in r]

    def report(self):
        rows = [r for r in self.rows.values() if r["day"] == self.day or "failed" not in r]
        return dict(day=self.day, games=_capacity(rows, "games", 10000),
                    seconds=_capacity(rows, "seconds", 21600),
                    incremental_usd=_capacity(rows, "incremental_usd", 0))

    def expired(self, row):
        since = datetime.fromisoformat(row["since"])
        return self.now < since or self.now >= since + timedelta(seconds=row["seconds"])

    def check(self, request):
        if reason := request.invalid_reason():
            return reason
        if request.attempt in self.rows:
            return "duplicate_attempt"
        if any(self.expired(r) for r in self.open):
            return "reconciliation_required"
        if len({r["experiment"] for r in self.open} | {request.experiment}) > 2:
            return "concurrency"
        total = sum(r["seconds"] for r in self.rows.values() if r["experiment"] == request.experiment)
        if total + request.seconds > 3600:
            return "experiment_seconds"
        end = self.now + timedelta(seconds=request.seconds)
        if end.astimezone(PACIFIC).date().isoformat() != self.day:
            return "crosses_midnight"
        report = self.report()
        if request.seconds > report["seconds"]["remaining"]:
            return "daily_seconds"
        if request.games > report["games"]["remaining"]:
            return "daily_games"
        return None


class Admission:
    def __init__(self, root: Path, *, probe, clock=lambda: datetime.now(timezone.utc)):
        self.controller = Controller(root)
        self.clock = clock
        self.probe = probe

    def report(self):
        with self.controller.locked_status() as state:
            return _Ledger(state["events"], self.clock()).report()

    def finish(self, attempt, *, seconds, games, failed=False):
        with self.controller.locked_status() as state:
            ledger = _Ledger(state["events"], self.clock())
            row = ledger.rows.get(attempt)
            if not row or "failed" in row:
                raise ValueError("invalid_completion")
            if _valid_usage(row, seconds, games, failed):
                state.append("finish", "worker accounting", attempt=attempt,
                             seconds=seconds, games=games, failed=failed)
                if failed and ledger.failures >= 2:
                    state.pause("repeated_infrastructure_failures")
                return
            state.pause("invalid_usage")
        # Raise outside the transaction so the safety pause commits.
        raise ValueError("invalid_usage")

    def check(self, request):
        return self._admit(request, reserve=False)

    def reserve(self, request):
        reason = self._admit(request, reserve=True)
        if reason:
            raise ValueError(reason)

    def poll(self, attempt, *, games=0):
        with self.controller.locked_status() as state:
            ledger = _Ledger(state["events"], self.clock())
            row = ledger.rows.get(attempt)
            if not row or "failed" in row:
                return "not_reserved"
            if reason := self._blocked(state, ledger, attempt):
                return reason
            if ledger.expired(row):
                return "attempt_seconds"
            if type(games) is not int or not 0 <= games < row["games"]:
                return "attempt_games"
            return None

    def _blocked(self, state, ledger, attempt=None):
        if state["mode"] not in ("idle", "running"):
            return state["mode"]
        if any(datetime.fromisoformat(r["since"]) > ledger.now for r in ledger.rows.values()):
            state.pause("unverified_clock")
            return "unverified_clock"
        try:
            conditions = self.probe()
        except OSError:
            conditions = None
        if not isinstance(conditions, Conditions) or not all(
                type(value) is bool for value in asdict(conditions).values()):
            state.pause("unverified_conditions")
            return "unverified_conditions"
        if not conditions.storage_safe:
            state.pause("unsafe_storage")
            return "unsafe_storage"
        if not conditions.awake:
            return "sleep"
        if conditions.on_battery:
            return "battery"
        if not conditions.idle and ledger.open and ledger.open[0]["attempt"] != attempt:
            return "active_use"
        return None

    def _admit(self, request, *, reserve):
        with self.controller.locked_status() as state:
            ledger = _Ledger(state["events"], self.clock())
            reason = self._blocked(state, ledger) or ledger.check(request)
            if not reason and reserve:
                state.append("reserve", "simulated local worker", day=ledger.day,
                             since=ledger.now.isoformat(), **asdict(request))
            return reason
