"""Optional weekly usage readings in the shared controller journal."""

from datetime import datetime, timedelta, timezone

from research_recovery import split_attempt


def utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("unverified_clock")
    return value.astimezone(timezone.utc)


def reading(used, reset_at, observed_at):
    reset, observed = utc(reset_at), utc(observed_at)
    if type(used) is not int or used < 0:
        raise ValueError("invalid_weekly_reading")
    return dict(used=used, reset_at=reset.isoformat(), observed_at=observed.isoformat())


def apply(state, event):
    observed = datetime.fromisoformat(event["observed_at"])
    reset = datetime.fromisoformat(event["reset_at"])
    conflict = None
    if baseline := state.get("meter_baseline"):
        if observed < datetime.fromisoformat(state["meter"]["observed_at"]):
            raise ValueError("unverified_clock")
        previous = datetime.fromisoformat(baseline["reset_at"])
        week = timedelta(days=7)
        expected = previous + ((observed - previous) // week + 1) * week
        if reset != expected:
            conflict = "weekly_reset_conflict"
        elif reset == previous and event["used"] < baseline["used"]:
            conflict = "weekly_usage_decreased"
    elif not timedelta(0) < reset - observed <= timedelta(days=7):
        raise ValueError("invalid_initial_reset")
    if not conflict:
        state["meter_baseline"] = event
        if event["reconcile"] is not True:
            conflict = state.get("meter_conflict")
    state.update(meter=event, meter_conflict=conflict)
    state.pop("meter_exception", None)


def approval(state, attempt_id, expires_at, now):
    now, expires = utc(now), utc(expires_at)
    experiment = split_attempt(attempt_id)[0]
    if (state["experiments"].get(experiment, {}).get("attempt_id") != attempt_id
            or any(e["action"] == "reserve" and e["attempt"] == attempt_id for e in state["events"])):
        raise ValueError("Expected an unreserved queued attempt")
    if (status(state, now)["blocker"] not in ("weekly_reset_conflict", "weekly_usage_decreased")
            or not now < expires <= datetime.fromisoformat(state["meter_baseline"]["reset_at"])):
        raise ValueError("Expected a current discrepancy and expiry within the window")
    return dict(attempt_id=attempt_id, approved_at=now.isoformat(), expires_at=expires.isoformat())


def blocker(state, now, experiment, attempt):
    meter = status(state, now)
    exception = meter["exception"]
    if exception and exception["attempt_id"] == attempt and split_attempt(attempt)[0] == experiment:
        return None
    return meter["blocker"]


def status(state, now):
    latest = state.get("meter")
    if not latest:
        return dict(status="unmetered", blocker=None, exception=None)
    blocker = state["meter_conflict"]
    if now < datetime.fromisoformat(latest["observed_at"]):
        blocker = "unverified_clock"
    elif not blocker and now >= datetime.fromisoformat(latest["reset_at"]):
        blocker = "weekly_reading_due"
    exception = None
    if owner := state.get("meter_exception"):
        attempt = owner["attempt_id"]
        if (datetime.fromisoformat(owner["approved_at"]) <= now < datetime.fromisoformat(owner["expires_at"])
                and state["experiments"][split_attempt(attempt)[0]]["attempt_id"] == attempt
                and not any(e["action"] == "finish" and e["attempt"] == attempt for e in state["events"])):
            exception = dict(attempt_id=attempt, expires_at=owner["expires_at"])
    return dict(status="blocked" if blocker else "current", blocker=blocker, exception=exception,
                **{key: latest[key] for key in ("used", "observed_at", "reset_at")})
