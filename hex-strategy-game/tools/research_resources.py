"""Local no-game resource admission for simulated research workers."""

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from research_controller import Controller

PACIFIC = ZoneInfo("America/Los_Angeles")


@dataclass(frozen=True)
class Request:
    experiment: str
    attempt: str
    seconds: int
    games: int
    incremental_usd: int


def _capacity(rows, key, limit):
    reserved = sum(row[key] for row in rows if "failed" not in row)
    used = sum(row[key] for row in rows if "failed" in row)
    return dict(used=used, reserved=reserved, remaining=limit - used - reserved)


class _Ledger:
    def __init__(self, events, now):
        self.now = now.astimezone(timezone.utc)
        self.day = self.now.astimezone(PACIFIC).date().isoformat()
        self.rows = {}
        for event in events:
            if event["action"] == "reserve":
                self.rows[event["attempt"]] = event.copy()
            elif event["action"] == "finish":
                self.rows[event["attempt"]].update(event)
        self.open = [r for r in self.rows.values() if "failed" not in r]

    def report(self):
        rows = [r for r in self.rows.values() if r["day"] == self.day or "failed" not in r]
        return dict(day=self.day, games=_capacity(rows, "games", 10000),
                    seconds=_capacity(rows, "seconds", 21600),
                    incremental_usd=_capacity(rows, "incremental_usd", 0))

    def check(self, request):
        if type(request.incremental_usd) is not int or request.incremental_usd != 0:
            return "unverified_cost"
        if not all(type(x) is int and x > 0 for x in (request.seconds, request.games)):
            return "invalid_budget"
        if not all(isinstance(x, str) and x.strip() for x in (request.experiment, request.attempt)):
            return "invalid_id"
        if request.attempt in self.rows:
            return "duplicate_attempt"
        if any(r["day"] != self.day for r in self.open):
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
    def __init__(self, root: Path, clock=lambda: datetime.now(timezone.utc)):
        self.controller = Controller(root)
        self.clock = clock

    def report(self):
        with self.controller.locked_status() as state:
            return _Ledger(state["events"], self.clock()).report()

    def finish(self, attempt, *, seconds, games, failed=False):
        with self.controller.locked_status() as state:
            row = _Ledger(state["events"], self.clock()).rows.get(attempt)
            if not row or "failed" in row or type(failed) is not bool:
                raise ValueError("invalid_completion")
            if not (type(seconds) is int and 0 < seconds <= row["seconds"]
                    and type(games) is int and 0 <= games <= row["games"]):
                raise ValueError("invalid_usage")
            state.append("finish", "worker accounting", attempt=attempt,
                         seconds=seconds, games=games, failed=failed)

    def check(self, request):
        return self._admit(request, reserve=False)

    def reserve(self, request):
        reason = self._admit(request, reserve=True)
        if reason:
            raise ValueError(reason)

    def _admit(self, request, *, reserve):
        with self.controller.locked_status() as state:
            ledger = _Ledger(state["events"], self.clock())
            reason = ledger.check(request)
            if not reason and reserve:
                state.append("reserve", "simulated local worker", day=ledger.day, **asdict(request))
            return reason
