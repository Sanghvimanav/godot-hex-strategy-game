"""Read-only operator view of a pinned dashboard snapshot."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import subprocess

from arena_dashboard import BAD_INPUT
from research_controller import _checksum
from research_execution import local_conditions
import research_meter
from research_resources import resource_blockers
from research_recovery import _summary


def local_json(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing or unsafe snapshot")
    return json.loads(path.read_text())


def context(controller, sha, now):
    unknown = dict(operator_context="unknown", retained_challengers="unknown",
                   unanswered_questions="unknown", approval_scope="unknown", check_ins="unknown")
    if not controller:
        return unknown
    path = controller.root / "operations.json"
    if not path.exists() and not path.is_symlink():
        return dict(unknown, check_ins="disabled")
    try:
        record = local_json(path)
        observed = datetime.fromisoformat(record["observed_at"])
        if (record["version"] != 1 or record["check_ins"] not in ("disabled", "paused", "enabled")
                or record["approval_scope"] not in ("none", "review_only", "supervised_step")):
            return unknown
        for name in ("retained_challengers", "unanswered_questions"):
            values = record[name]
            if not isinstance(values, list) or not all(re.fullmatch("[a-z0-9][a-z0-9_-]{0,127}", v) for v in values):
                return unknown
        if (sha == "unknown" or record["integration_revision"] != sha
                or not timedelta() <= now - observed <= timedelta(minutes=30)):
            return dict(unknown, operator_context="stale", observed_at=observed.isoformat())
        return dict(operator_context="current", observed_at=observed.isoformat(),
                    **{key: record[key] for key in unknown if key != "operator_context"})
    except BAD_INPUT:
        return unknown


def revision():
    try:
        sha = subprocess.check_output(["git", "rev-parse", "--verify", "HEAD"],
                                      cwd=Path(__file__).resolve().parent, text=True,
                                      stderr=subprocess.DEVNULL, timeout=1).strip()
        if re.fullmatch("[0-9a-f]{40}", sha):
            return sha
    except (OSError, subprocess.SubprocessError):
        pass
    return "unknown"


def receipts(state, arm):
    """Include prior attempts only along the journal's replacement chain."""
    exp = arm["experiment_id"]
    completed = set()
    for event in state["events"]:
        if event["action"] == "queue" and event.get("replaces") == exp + ":1":
            completed.update(_summary(state, exp)["results"])
            exp = event["experiment_id"]
    current = _summary(state, exp)
    if current["attempt_id"] != arm["attempt_id"]:
        raise ValueError("Wrong attempt")
    return completed.union(current["results"])


def saved_report(controller, now, journal, *, supervised):
    """Read a #197 preview or #198 report without disclosing IDs, plans or approval digests."""
    if not controller:
        return "unknown"
    path = controller.root / ("supervised-report.json" if supervised else "recovery-preview.json")
    try:
        record = local_json(path)
        age = now.timestamp() - path.stat().st_mtime
        if record["journal" if supervised else "journal_sha256"] != journal or not -1 <= age <= 1800:
            return "stale"
        totals = dict(completed=0, missing=0, uncertain=0, active=0, unstarted=0)
        seen = set()
        for arm in record["arms"]:
            exp = arm["experiment_id"]
            if exp in seen:
                return "unknown"
            seen.add(exp)
            plan = controller.state["experiments"][exp]["plan"]
            budget = plan["budget"]["games"]
            if receipts(controller.state, arm) != set(arm["completed"]):
                return "unknown"
            if supervised and record["plans"][len(seen)-1] != plan:
                return "unknown"
            ids = set()
            for field in totals:
                games = arm[field]
                if not isinstance(games, list) or len(ids.union(games)) != len(ids) + len(games):
                    return "unknown"
                ids.update(games)
                totals[field] += len(games)
            if len(ids) != budget or (supervised and
                    (arm["expected"] != budget or arm["verified"] != len(arm["completed"]))):
                return "unknown"
        if not seen:
            return "unknown"
        if not supervised:
            return totals
        expected = sum(totals.values())
        verified = totals["completed"]
        if (len(record["plans"]) != len(seen) or record["expected"] != expected or record["verified"] != verified
                or type(record["complete"]) is not bool or (record["complete"] and verified != expected)):
            return "unknown"
        return dict(expected=expected, verified=verified, pending_games=expected-verified,
                    complete=record["complete"])
    except BAD_INPUT:
        return "unknown"


def admission(controller, now, probe):
    if not controller:
        return dict(power="unknown", weekly_meter=dict(status="unknown"), admission_blockers=["unavailable"])
    try:
        conditions = probe() if probe else local_conditions(controller.root)
    except BAD_INPUT + (subprocess.SubprocessError,):
        conditions = None
    blockers = resource_blockers(controller.state, now, conditions)
    power = "unknown" if "unverified_conditions" in blockers else "battery" if conditions.on_battery else "AC"
    if controller.state.get("simulation"):
        blockers.append("simulation")
    return dict(power=power, weekly_meter=research_meter.status(controller.state, now), admission_blockers=blockers)


def overview(data, roster, now, controller=None, probe=None):
    rows = data["experiments"]
    verified = [row for row in rows if row["status"] == "completed" and row["at"]]
    last = max(verified, key=lambda r: datetime.fromisoformat(r["at"]), default=None)
    pending = "unknown"
    if controller and all(row["status"] != "unavailable" for row in rows):
        pending = sum(row["limit"] - len(row.get("games", [])) for row in rows
                      if row["status"] in ("planned", "in_progress"))
    try:
        champion = roster["opponents"]["champion"][0]["name"]
        if not re.fullmatch("[a-zA-Z0-9_-]+", champion):
            champion = "unknown"
    except BAD_INPUT:
        champion = "unknown"
    sha = revision()
    journal = _checksum(controller.state["events"]) if controller else None
    return dict(as_of=now.isoformat(), integration_revision=sha, **context(controller, sha, now),
                **admission(controller, now, probe),
                recovery=saved_report(controller, now, journal, supervised=False),
                supervised=saved_report(controller, now, journal, supervised=True),
                champion=champion,
                controller=data["mode"], index=data["index"], campaign="inactive",
                resources=data["resources"], pending_games=pending,
                last_verified_run=dict(id=last["id"], at=last["at"]) if last else "unknown")
