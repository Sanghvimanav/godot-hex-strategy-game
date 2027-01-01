"""Read-only operator view of a pinned dashboard snapshot."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import subprocess

from arena_dashboard import BAD_INPUT
from research_controller import _checksum
from research_execution import local_conditions, paired_jobs
import research_meter
from research_resources import resource_blockers
from research_recovery import _summary, attempt_id, split_attempt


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
        if (type(record["version"]) is not int or record["version"] != 1
                or record["check_ins"] not in ("disabled", "paused", "enabled")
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


def receipts(state, arm, plan):
    """Include prior attempts only along the journal's replacement chain."""
    exp = arm["experiment_id"]
    seeds = plan["record"]["frozen_conditions"]["seeds"]
    if not isinstance(seeds, list) or any(type(seed) is not int for seed in seeds):
        raise ValueError("Missing paired openings")
    games = list(paired_jobs(seeds))
    if len(games) != plan["budget"]["games"] or len(games) != len(seeds)*2:
        raise ValueError("Unexpected roster size")
    completed = {}
    for event in state["events"]:
        if event["action"] == "queue" and event.get("replaces") == attempt_id(exp):
            previous = _summary(state, exp)
            if not previous["acknowledged_failure"] or previous["pending"] != event["games"]:
                raise ValueError("Invalid replacement")
            completed.update(previous["results"])
            exp = event["experiment_id"]
    current = _summary(state, exp)
    if current["attempt_id"] != arm["attempt_id"]:
        raise ValueError("Wrong attempt")
    outstanding = [game for game in games if game not in completed]
    if current["worker"] and set(outstanding) != set(current["results"]).union(current["pending"]):
        raise ValueError("Invalid assignment")
    completed.update(current["results"])
    pending = [game for game in games if game not in completed]
    reserved = any(e["action"] == "reserve" and e["attempt"] == arm["attempt_id"] for e in state["events"])
    # Saved files cannot attest to live worker presence or absence.
    unstarted = not (reserved or current["worker"] or arm.get("pending_artifacts"))
    if (arm["completed"] != [game for game in games if game in completed]
            or arm["active"] != [] or arm["missing"] != []
            or arm["uncertain"] != ([] if unstarted else pending)
            or arm["unstarted"] != (pending if unstarted else [])):
        raise ValueError("Unverified roster")
    return completed, len(current["results"])


def check_counts(report, expected, verified):
    for name, count in (("expected", expected), ("verified", verified)):
        if type(report[name]) is not int or report[name] != count:
            raise ValueError("Inconsistent report count")


def supervised_arm(state, arm, plan, results, current_count):
    expected = plan["budget"]["games"]
    check_counts(arm, expected, len(results))
    outcomes = {game: receipt["outcome"] for game, receipt in results.items()}
    if arm["outcomes"] != outcomes:
        raise ValueError("Inconsistent outcomes")
    finish = next((event for event in state["events"] if event["action"] == "finish"
                   and event["attempt"] == arm["attempt_id"]), None)
    settled = bool(finish and not finish["failed"] and finish["games"] == current_count)
    ready = settled and len(results) == expected
    source = next(event for event in state["events"] if event["action"] == "queue"
                  and event["experiment_id"] == arm["experiment_id"])
    supervised = source.get("supervised", {}).get("schema") == 2
    finalizing = arm.get("needs_finalization", False)
    if supervised and ready:
        item = state["experiments"][split_attempt(arm["attempt_id"])[0]]
        links = [ref for ref in item["evidence"] if ref.startswith("arena:")]
        if arm["needs_finalization"] is not (not links) or (links and links != ["arena:" + arm["record_sha256"]]):
            raise ValueError("Inconsistent record")
    if type(finalizing) is not bool or (finalizing and not ready) or arm["complete"] is not (ready and not finalizing):
        raise ValueError("Inconsistent completion")
    if not arm["complete"]:
        if "accepted" in arm:
            raise ValueError("Premature acceptance")
        return settled, None
    accepted = "unresolved" not in outcomes.values()
    if supervised and "diagnostic" in arm["experiment_id"]:
        target, allowed = arm["targets"], arm["mirrored"]["allow_progression"]
        if type(target) is not bool or type(allowed) is not bool:
            raise ValueError("Invalid gate")
        accepted = target and allowed
    if arm["accepted"] is not accepted:
        raise ValueError("Inconsistent acceptance")
    return settled, accepted


def saved_report(controller, now, journal, sha, *, supervised):
    """Read a #197 preview or #198 report without disclosing IDs, plans or approval digests."""
    if not controller:
        return "unknown"
    path = controller.root / ("supervised-report.json" if supervised else "recovery-preview.json")
    try:
        record = local_json(path)
        age = now.timestamp() - path.stat().st_mtime
        if (sha == "unknown" or record["integration_revision"] != sha
                or record["journal" if supervised else "journal_sha256"] != journal or not -1 <= age <= 1800):
            return "stale"
        totals = dict(completed=0, missing=0, uncertain=0, active=0, unstarted=0)
        seen = set()
        settled_arms = 0
        decisions = []
        for arm in record["arms"]:
            exp = arm["experiment_id"]
            if exp in seen:
                return "unknown"
            seen.add(exp)
            plan = controller.state["experiments"][exp]["plan"]
            results, current_count = receipts(controller.state, arm, plan)
            for field in totals:
                totals[field] += len(arm[field])
            if supervised:
                if _checksum(record["plans"][len(seen)-1]) != _checksum(plan):
                    return "unknown"
                settled, accepted = supervised_arm(controller.state, arm, plan, results, current_count)
                settled_arms += settled
                decisions.append(accepted)
        if not seen:
            return "unknown"
        if not supervised:
            return totals
        expected = sum(totals.values())
        verified = totals["completed"]
        check_counts(record, expected, verified)
        complete = None not in decisions
        if len(record["plans"]) != len(seen) or record["complete"] is not complete:
            return "unknown"
        return dict(expected=expected, verified=verified, pending_games=expected-verified,
                    settled_arms=settled_arms, arms=len(seen), complete=complete,
                    accepted=False if False in decisions else True if complete else None)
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
    if controller and all(row["status"] not in ("unavailable", "invalidated") for row in rows):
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
                recovery=saved_report(controller, now, journal, sha, supervised=False),
                supervised=saved_report(controller, now, journal, sha, supervised=True),
                champion=champion,
                controller=data["mode"], index=data["index"], campaign="inactive",
                resources=data["resources"], pending_games=pending,
                last_verified_run=dict(id=last["id"], at=last["at"]) if last else "unknown")
