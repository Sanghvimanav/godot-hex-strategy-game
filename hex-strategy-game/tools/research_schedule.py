"""Synthetic clock only. No dispatch, external notifications or timers."""

from datetime import datetime, timedelta, timezone

from research_recovery import _summary as recovery_summary
from research_resources import Admission, PACIFIC, _Ledger


def _utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("unverified_clock")
    return value.astimezone(timezone.utc)


def _periods(previous, now, first, expired):
    # Catch up once per type. Date arithmetic avoids skipped and repeated hours.
    local = now.astimezone(PACIFIC)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    for kind, due in (("nightly", midnight), ("daily", midnight.replace(hour=8))):
        if due > now:
            due -= timedelta(days=1)
        if previous < due or (first and previous == due):
            yield kind
    if expired:
        yield "weekly"


def _summary(events):
    directions = {}
    games = seconds = failures = 0
    for event in events:
        if event["action"] == "finish":
            games += event["games"]
            seconds += event["seconds"]
            failures += int(event["failed"])
        elif event["action"] == "iteration":
            decision = event["decision"]
            counts = directions.setdefault(decision["direction"], {})
            outcome = decision["outcome"]
            counts[outcome] = counts.get(outcome, 0) + 1
            counts["next_action"] = decision["next_action"]
    return dict(games=games, seconds=seconds, failures=failures, directions=directions)


def iteration_alerts(event):
    """Render a compact local alert list from a reviewed iteration event."""
    decision = event["decision"]
    reasons = set(decision["blocks"])
    regressions = {"critical_tactical_failure", "material_latency_regression",
                   "turn_budget_exceeded", "investigate_decline", "regression_failed"}
    kinds = []
    if reasons & regressions:
        kinds.append("regression")
    if reasons - regressions or decision.get("next_action") == "pause_direction":
        kinds.append("blocker")
    if decision["maturity"] == "Promotion-ready":
        kinds.append("qualification")
    if decision["owner_review"]:
        kinds.append("owner_decision")
    return [dict(kind=kind, attempt=event["attempt_id"]) for kind in kinds]


def check(state, now, start, conditions):
    if not state.get("simulation"):
        raise ValueError("Requires a fresh simulation directory")
    now, start = _utc(now), _utc(start)
    end = start + timedelta(days=7)
    last = state.get("schedule")
    previous = datetime.fromisoformat(last["checked"]) if last else start
    if now < previous or (last and last["end"] != end.isoformat()):
        raise ValueError("Clock rollback or changed campaign")
    if last and last["expired"]:
        return {"status": "expired", "reports": []}
    expired = now >= end
    if expired and state["mode"] != "stopped":
        state._append("stop", "Seven-day deadline", mode="stopped")

    events = state["events"]
    ledger = _Ledger(events, now)
    blocked = Admission._blocked(state, ledger, (conditions, float("inf")))
    if not blocked and state["mode"] != "running":
        blocked = "idle"
    stale = {r["attempt"] for r in ledger.open if ledger.expired(r)}
    for experiment in state["experiments"]:
        worker = recovery_summary(state, experiment)
        attempt = worker["attempt_id"]
        if attempt in worker["abandoned"] or (
                worker["worker"] and worker["pending"] and attempt not in ledger.rows):
            stale.add(attempt)
    capacity = ledger.report()
    if stale and state["mode"] == "running":
        blocked = "reconciliation_required"
    if not blocked:
        blocked = ledger.campaign_limit()
    if not blocked:
        for resource in ("games", "seconds"):
            if capacity[resource]["remaining"] <= 0:
                blocked = "daily_" + resource
                break
    reports = []
    cursors = dict(last["cursors"]) if last else {}
    for kind in _periods(previous, now, not last, expired):
        summary = _summary(events[cursors.get(kind, 0):])
        reports.append(dict(kind=kind, stale=sorted(stale), capacity=capacity, **summary))
        cursors[kind] = len(events)
    if blocked and blocked not in ("stopped", "idle", "sleep", "battery", "active_use") and (
            not last or last["blocked"] != blocked or last["stale"] != sorted(stale)):
        reports.append(dict(kind="blocker", reason=blocked, stale=sorted(stale)))
    for event in events[cursors.get("alerts", 0):]:
        if event["action"] == "iteration":
            reports.extend(iteration_alerts(event))
        if event["action"] == "finish" and event["failed"]:
            reports.append(dict(kind="blocker", reason="failed", attempt=event["attempt"]))
    cursors["alerts"] = len(events)
    if not blocked:
        for event in events[cursors.get("analysis", 0):]:
            if event["action"] == "finish" and not event["failed"]:
                reports.append(dict(kind="completion", attempt=event["attempt"], games=event["games"]))
        cursors["analysis"] = len(events)
    slot = (now - start) // timedelta(minutes=30)
    result = dict(reports=reports, blocked=blocked, stale=sorted(stale))
    if (not reports and last and last["slot"] == slot and last["blocked"] == blocked
            and last["stale"] == sorted(stale)):
        return dict(result, status="unchanged")
    for index, report in enumerate(reports):
        report.update(id=f"{len(events)}-{index}", as_of=now.isoformat())
    state._append("schedule", "Simulated check", checked=now.isoformat(),
                  end=end.isoformat(), expired=expired, slot=slot, cursors=cursors, **result)
    return dict(result, status="expired" if expired else "checked")


def demo():
    """Show a synthetic completion, missed checks, expiry and example alert templates."""
    import tempfile
    from pathlib import Path
    from research_controller import Controller
    from research_resources import Conditions, Request

    start = datetime(2026, 3, 7, 15, 30, tzinfo=timezone.utc)
    ac = Conditions(awake=True, on_battery=False, idle=True, storage_safe=True)
    with tempfile.TemporaryDirectory() as directory:
        controller = Controller.new_simulation(Path(directory) / "demo")
        controller.start("Synthetic clock")
        controller.schedule(start, simulation_start=start, conditions=ac)
        ledger = Admission(controller.root, clock=lambda: start, probe=lambda: ac)
        ledger.reserve(Request("fixture", "fixture:1", 90, 2, 0))
        ledger.finish("fixture:1", seconds=5, games=2)
        checked = controller.schedule(start + timedelta(minutes=1), simulation_start=start, conditions=ac)
        controller.delivery(checked["reports"][0]["id"], success=False)
        controller.schedule(start + timedelta(minutes=30), simulation_start=start, conditions=ac)
        final = controller.schedule(start + timedelta(days=7), simulation_start=start, conditions=ac)
        state = controller.status()
        reports = list(state["pending"].values())
        # Render examples without adding any invented review to the journal.
        for attempt, maturity, blocks in (
                ("danger:1", "Experimental", ["critical_tactical_failure", "daily_seconds"]),
                ("review:1", "Promotion-ready", [])):
            decision = dict(maturity=maturity, blocks=blocks, owner_review=not blocks)
            alerts = iteration_alerts(dict(attempt_id=attempt, decision=decision))
            reports.extend(dict(alert, example=True) for alert in alerts)
        return dict(enabled=False, status=final["status"], reports=reports,
                    delivery_failures=state["delivery_failures"], games_launched=0)


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("demo",))
    parser.parse_args()
    print(json.dumps(demo(), indent=2))
