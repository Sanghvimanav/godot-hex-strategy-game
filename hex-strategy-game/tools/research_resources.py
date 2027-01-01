"""Local no-game resource admission for simulated research workers."""

import re
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock, Thread
from time import monotonic
from zoneinfo import ZoneInfo

import research_meter
from research_controller import DAILY_GAMES, EXPERIMENT_SECONDS, Controller

PROBE_TIMEOUT_SECONDS = 1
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

    def invalid_reason(self, *, compute_only=False):
        if type(self.incremental_usd) is not int or self.incremental_usd != 0:
            return "unverified_cost"
        if (type(self.seconds) is not int or self.seconds <= 0 or type(self.games) is not int
                or (self.games != 0 if compute_only else self.games <= 0)):
            return "invalid_budget"
        if not all(isinstance(x, str) and x.strip() == x and x for x in (self.experiment, self.attempt)):
            return "invalid_id"
        return None


DIAGNOSTIC = "exp-p3-266-common-reply-1"


def diagnostic_history(event):
    return (event.get("experiment") == DIAGNOSTIC or event.get("experiment_id") == DIAGNOSTIC
            or any(str(event.get(k, "")).startswith(DIAGNOSTIC + ":") for k in ("attempt", "attempt_id")))


def diagnostic_request(request, review):
    return (request.experiment == DIAGNOSTIC
            and request.attempt == request.experiment + ":1"
            and not request.invalid_reason(compute_only=True) and request.seconds <= 1800
            and type(review) is dict and set(review) == {
                "revision", "protocol_sha256", "runner_sha256", "entry", "standards", "spec", "scientific"}
            and all(review[k] is True for k in ("standards", "spec", "scientific"))
            and all(type(review[k]) is str and re.fullmatch(pattern, review[k])
                    for k, pattern in (("revision", "[a-f0-9]{40}"), ("entry", "[A-Za-z_]\\w*"),
                                       ("protocol_sha256", "[a-f0-9]{64}"), ("runner_sha256", "[a-f0-9]{64}"))))


def _valid_usage(row, seconds, games, failed, overrun=False):
    return (type(failed) is bool and type(seconds) is int and 0 < seconds
            and (seconds <= row["seconds"] or (failed and overrun is True))
            and type(games) is int and row["observed"] <= games <= row["games"])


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
        diagnostic_attempt = None
        for index, event in enumerate(events):
            if event["action"] == "reserve":
                request = Request(event["experiment"], event["attempt"], event["seconds"],
                                  event["games"], event["incremental_usd"])
                since = datetime.fromisoformat(event["since"])
                compute_only = event.get("compute_only") is True and "training" in event
                if diagnostic_attempt and "failed" not in self.rows[diagnostic_attempt]:
                    raise ValueError("invalid_accounting")
                if "diagnostic" in event:
                    if (any(diagnostic_history(e) for e in events[:index])
                            or any("failed" not in row for row in self.rows.values())
                            or set(event) != {"action", "reason", "at", "day", "since", "experiment",
                                              "attempt", "seconds", "games", "incremental_usd",
                                              "compute_only", "diagnostic"}):
                        raise ValueError("invalid_accounting")
                    diagnostic_attempt = request.attempt
                    if ("training" in event or event.get("compute_only") is not True
                            or not diagnostic_request(request, event["diagnostic"])):
                        raise ValueError("invalid_accounting")
                    compute_only = True
                if (request.invalid_reason(compute_only=compute_only) or request.attempt in self.rows
                        or since.utcoffset() is None
                        or event["day"] != since.astimezone(PACIFIC).date().isoformat()):
                    raise ValueError("invalid_accounting")
                self.rows[request.attempt] = dict(event, observed=0)
            elif event["action"] == "usage":
                row = self.rows.get(event["attempt"])
                games = event["games"]
                if (not row or "failed" in row or type(games) is not int
                        or not row["observed"] < games <= row["games"]):
                    raise ValueError("invalid_accounting")
                row["observed"] = games
            elif event["action"] == "finish":
                row = self.rows.get(event["attempt"])
                if not row or "failed" in row or not _valid_usage(
                        row, event["seconds"], event["games"], event["failed"], event.get("overrun")):
                    raise ValueError("invalid_accounting")
                row.update(seconds=event["seconds"], games=event["games"], failed=event["failed"])
                self.failures = self.failures + 1 if event["failed"] else 0
            elif event["action"] == "resume":
                self.failures = 0
        self.open = [r for r in self.rows.values() if "failed" not in r]

    def report(self):
        rows = [r for r in self.rows.values() if r["day"] == self.day or "failed" not in r]
        return dict(day=self.day, games=_capacity(rows, "games", DAILY_GAMES),
                    seconds=_capacity(rows, "seconds", 21600),
                    incremental_usd=_capacity(rows, "incremental_usd", 0))

    def campaign_limit(self, seconds=1, games=1):
        for key, requested, cap in (("games", games, 7 * DAILY_GAMES), ("seconds", seconds, 7 * 21600)):
            if requested + sum(row[key] for row in self.rows.values()) > cap:
                return "campaign_" + key
        return None

    def expired(self, row):
        since = datetime.fromisoformat(row["since"])
        return self.now < since or self.now >= since + timedelta(seconds=row["seconds"])

    def stale_attempts(self, state):
        from research_recovery import _summary
        stale = {row["attempt"] for row in self.open if self.expired(row)}
        active = {row["attempt"] for row in self.open}
        for experiment in state["experiments"]:
            worker = _summary(state, experiment)
            attempt = worker["attempt_id"]
            if worker["pending"] and worker["worker"] and not worker["acknowledged_failure"] and (
                    attempt in worker["abandoned"] or attempt not in active):
                stale.add(attempt)
        return sorted(stale)

    def check(self, request, *, compute_only=False):
        if reason := request.invalid_reason(compute_only=compute_only):
            return reason
        if request.attempt in self.rows:
            return "duplicate_attempt"
        if len({r["experiment"] for r in self.open} | {request.experiment}) > 2:
            return "concurrency"
        total = sum(r["seconds"] for r in self.rows.values() if r["experiment"] == request.experiment)
        if total + request.seconds > EXPERIMENT_SECONDS:
            return "experiment_seconds"
        end = self.now + timedelta(seconds=request.seconds)
        if end.astimezone(PACIFIC).date().isoformat() != self.day:
            return "crosses_midnight"
        return next(self.daily_limits(request.seconds, request.games), None)

    def daily_limits(self, seconds=1, games=1):
        report = self.report()
        for key, requested in (("seconds", seconds), ("games", games)):
            if requested > report[key]["remaining"]:
                yield "daily_" + key


class Admission:
    def __init__(self, root: Path, *, probe, clock=lambda: datetime.now(timezone.utc)):
        self.controller = Controller(root)
        self.clock = clock
        self.probe = probe
        self._probe_lock = Lock()

    def report(self):
        with self.controller.locked_status() as state:
            ledger = _Ledger(state["events"], self.clock())
            report = ledger.report()
            if "meter" in state:
                report["weekly_meter"] = research_meter.status(state, ledger.now)
            return report

    def finish(self, attempt, *, seconds, games, failed=False, settle_overrun=False):
        with self.controller.locked_status() as state:
            if self._finish_locked(state, attempt, seconds, games, failed, settle_overrun):
                return
        # Raise outside the transaction so the safety pause commits.
        raise ValueError("invalid_usage")

    def _finish_locked(self, state, attempt, seconds, games, failed, settle_overrun, *, diagnostic_owner=False, **details):
        ledger = _Ledger(state["events"], self.clock())
        row = ledger.rows.get(attempt)
        if not row or "failed" in row:
            raise ValueError("invalid_completion")
        # Only the supervisor may release a live diagnostic. After verified
        # worker loss, ordinary reconciliation can charge the full expired lease.
        if "diagnostic" in row and not diagnostic_owner and not (
                failed is True and type(seconds) is int and seconds >= row["seconds"]
                and ledger.now >= datetime.fromisoformat(row["since"]) + timedelta(seconds=row["seconds"])):
            raise ValueError("active_diagnostic")
        if _valid_usage(row, seconds, games, failed, settle_overrun):
            if seconds > row["seconds"]:
                state.pause("worker_overrun")
                state.append("finish", "charged actual overrun", attempt=attempt,
                             seconds=seconds, games=games, failed=True, overrun=True, **details)
                return True
            state.append("finish", "worker accounting", attempt=attempt,
                         seconds=seconds, games=games, failed=failed, **details)
            if failed and ledger.failures >= 2:
                state.pause("repeated_infrastructure_failures")
            return True
        state.pause("invalid_usage")
        return False

    def check(self, request):
        return self._admit(request, reserve=False)

    def reserve(self, request):
        reason = self._admit(request, reserve=True)
        if reason:
            raise ValueError(reason)

    def poll(self, attempt, *, games=0):
        sample = self._sample()
        with self.controller.locked_status() as state:
            ledger = _Ledger(state["events"], self.clock())
            row = ledger.rows.get(attempt)
            if not row or "failed" in row:
                return "not_reserved"
            if type(games) is not int or not row["observed"] <= games <= row["games"]:
                state.pause("invalid_usage")
                return "invalid_usage"
            if games > row["observed"]:
                state.append("usage", "worker game count", attempt=attempt, games=games)
            if reason := self._blocked(state, ledger, sample, attempt):
                return reason
            if "diagnostic" in row and (state["mode"] != "running" or state.get("simulation")
                                        or state.get("schedule") or row["experiment"] in state["experiments"]):
                return "inactive_diagnostic"
            if "training" in row:
                from research_learning import training_blocker
                if reason := training_blocker(self.controller.root, state, row["training"], ledger):
                    return reason
            # A late receipt or returning predecessor invalidates this assignment.
            ancestor = attempt
            for event in reversed(state["events"]):
                if event["action"] == "queue" and event.get("attempt_id") == ancestor and "replaces" in event:
                    from research_recovery import _summary
                    ancestor = event["replaces"]
                    source = _summary(state, ancestor.split(":")[0])
                    if not source["acknowledged_failure"] or source["pending"] != event["games"]:
                        state.pause("reconciliation_required")
                        return "reconciliation_required"
            if reason := research_meter.blocker(state, ledger.now, row["experiment"], attempt):
                return reason
            if ledger.expired(row):
                return "attempt_seconds"
            if games == row["games"] and not row.get("compute_only"):
                return "attempt_games"
            return None

    def _sample(self):
        # Never wait on the machine probe while holding the queue lock. A hung
        # probe keeps this adapter busy so repeated checks cannot pile up threads.
        deadline = monotonic() + PROBE_TIMEOUT_SECONDS
        if not self._probe_lock.acquire(timeout=PROBE_TIMEOUT_SECONDS):
            return None, deadline
        conditions = None

        def sample():
            nonlocal conditions
            try:
                conditions = self.probe()
            except Exception:
                # A failed external adapter cannot attest to safe conditions.
                pass
            finally:
                self._probe_lock.release()

        worker = Thread(target=sample, daemon=True)
        try:
            worker.start()
        except RuntimeError:
            self._probe_lock.release()
            return None, deadline
        worker.join(max(0, deadline - monotonic()))
        return conditions, deadline

    @staticmethod
    def _blocked(state, ledger, sample, attempt=None):
        state.expire_meter(ledger.now)
        conditions, deadline = sample
        if monotonic() >= deadline:
            conditions = None
        reason = next(_blockers(state, ledger, conditions, attempt), None)
        if reason in {"unverified_clock", "unverified_conditions", "unsafe_storage"}:
            state.pause(reason)
        return reason

    def _admit(self, request, *, reserve):
        sample = self._sample()
        with self.controller.locked_status() as state:
            return self._admit_locked(state, request, sample, reserve=reserve)

    def _admit_locked(self, state, request, sample, *, reserve, **details):
        """Keep scoped replacement authorization and reservation atomic."""
        ledger = _Ledger(state["events"], self.clock())
        if state.get("simulation") and not state.get("schedule"):
            return "campaign_uninitialized"
        reason = self._blocked(state, ledger, sample)
        if state["experiments"].get(request.experiment, {}).get("offline"):
            return "duplicate_attempt"
        if not reason and any(request.experiment in event["decision"].get("closed_arms", [])
                              for event in state["events"] if event["action"] == "iteration"):
            return "comparison_closed"
        if not reason and ledger.stale_attempts(state):
            return "reconciliation_required"
        reason = reason or ledger.check(request, compute_only=details.get("compute_only", False))
        reason = reason or research_meter.blocker(state, ledger.now, request.experiment, request.attempt)
        if not reason and (schedule := state.get("schedule")):
            if ledger.now + timedelta(seconds=request.seconds) > datetime.fromisoformat(schedule["end"]):
                return "campaign_expired"
            reason = ledger.campaign_limit(request.seconds, request.games)
        if not reason and any(e["action"] == "recovery" and e["experiment_id"] == request.experiment
                              and e["data"]["kind"] == "acknowledged_failure" for e in state["events"]):
            return "failed_attempt_closed"
        if not reason and "training" in details:
            from research_learning import training_blocker
            reason = training_blocker(self.controller.root, state, details["training"], ledger, request)
        if not reason and any("diagnostic" in row for row in ledger.open):
            return "concurrency"
        if not reason and reserve:
            state.append("reserve", "simulated local worker", day=ledger.day,
                         since=ledger.now.isoformat(), **asdict(request), **details)
        return reason


def _blockers(state, ledger, conditions, attempt=None):
    if state["mode"] not in ("idle", "running"):
        yield state["mode"]
    if any(datetime.fromisoformat(r["since"]) > ledger.now for r in ledger.rows.values()):
        yield "unverified_clock"
    if schedule := state.get("schedule"):
        if schedule["expired"] or ledger.now >= datetime.fromisoformat(schedule["end"]):
            yield "campaign_expired"
        if ledger.now < datetime.fromisoformat(schedule["checked"]):
            yield "unverified_clock"
    if not isinstance(conditions, Conditions) or not all(
            type(value) is bool for value in asdict(conditions).values()):
        yield "unverified_conditions"
        return
    if not conditions.storage_safe:
        yield "unsafe_storage"
    if not conditions.awake:
        yield "sleep"
    if conditions.on_battery:
        yield "battery"
    if not conditions.idle and ledger.open and ledger.open[0]["attempt"] != attempt:
        yield "active_use"


def resource_blockers(state, now, conditions):
    """List request-independent blockers without probing, pausing or reserving."""
    ledger = _Ledger(state["events"], now)
    reasons = list(_blockers(state, ledger, conditions))
    if state.get("simulation") and not state.get("schedule"):
        reasons.append("campaign_uninitialized")
    if state.get("schedule") and (reason := ledger.campaign_limit()):
        reasons.append(reason)
    if ledger.stale_attempts(state):
        reasons.append("reconciliation_required")
    reasons.extend(ledger.daily_limits())
    if reason := research_meter.status(state, ledger.now)["blocker"]:
        reasons.append(reason)
    return list(dict.fromkeys(reasons))


def budget_summary(events, now):
    """Summarize a consistent controller snapshot without reacquiring its lock."""
    return _Ledger(events, now).report()
