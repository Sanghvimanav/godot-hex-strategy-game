"""Offline activation check for one local, supervised development plan."""
import argparse
import json
import math
import os
import time
from pathlib import Path
import subprocess
import sys
import tempfile

from research_controller import Controller
from research_execution import PROJECT, ROOT, digest, encode, match, run, snapshot


def check_mechanism(trace, flag):
    joint = flag == "joint_edits"
    selection = "selected" if joint else "worst_for_selected"
    event = trace[flag]
    if not isinstance(event, dict):
        raise ValueError("Missing mechanism trace")
    slot = event.get("slot")
    width = trace["considered"]["own" if joint else "opponent"]
    allowed_slots = range(1 if joint else 0, width) if event.get("eligible") else (-1,)
    if (not event.get("reason")
            or any(type(event.get(key)) is not bool for key in ("eligible", "replaced", selection))
            or (not joint and event["eligible"]
                and (width != 4 or trace["generated"]["opponent"] <= width))
            or type(slot) is not int or slot not in allowed_slots
            or event["replaced"] != (event["reason"] == "replaced")):
        raise ValueError("Missing or inconsistent mechanism trace")
    if not event["replaced"]:
        if event[selection] or event.get("worst_ranks") or "added" in event or "removed" in event:
            raise ValueError("Unexpected replacement evidence")
        return
    added = event.get("added")
    if (not event["eligible"] or not isinstance(added, list)
            or not isinstance(event.get("removed"), list) or added == event["removed"]):
        raise ValueError("Invalid replacement actions")
    if joint:
        if (not any(row["actions"] == added for row in trace["ranked"])
                or event["selected"] != (trace["selected_actions"] == added)):
            raise ValueError("Joint edit disagrees with ranked actions")
    else:
        ranks = [i for i, row in enumerate(trace["ranked"]) if row["worst_response_actions"] == added]
        if event.get("worst_ranks") != ranks or event["worst_for_selected"] != (trace["selected_rank"] in ranks):
            raise ValueError("Distinct threat disagrees with ranked replies")


def check_trace(decision, profile):
    trace = decision.get("trace")
    if not trace:
        raise ValueError("Missing replacement trace")
    own, replies = trace["considered"]["own"], trace["considered"]["opponent"]
    rank = trace["selected_rank"]
    generated = trace["generated"]["opponent"]
    for row in trace["ranked"]:
        if (not isinstance(row, dict) or not isinstance(row.get("actions"), list)
                or not isinstance(row.get("worst_response_actions"), list)
                or type(row.get("pruned")) is not bool
                or any(type(row.get(key)) not in (int, float) or not math.isfinite(row[key])
                       for key in ("proposal_score", "worst_case_score", "average_score"))
                or (generated == 0 and row["worst_response_actions"])):
            raise ValueError("Incomplete or inconsistent ranked trace")
    if (not 0 < own <= profile["own"] or not 0 < replies <= profile["replies"]
            or trace["generated"]["own"] < own or generated < 0 or max(1, generated) < replies
            or not 0 < trace["simulations_run"] == decision["simulations"] <= own * replies
            or len(trace["ranked"]) != own or not 0 <= rank < own
            or trace["ranked"][rank]["actions"] != trace["selected_actions"]
            or trace["selected_actions"] != decision["actions"]
            or trace["ranked"][rank]["worst_case_score"] != trace["selected_score"]):
        raise ValueError("Inconsistent decision trace")
    for flag in ("joint_edits", "distinct_threats"):
        if (flag in trace) != profile.get("flags", {}).get(flag, False):
            raise ValueError("Unexpected or missing mechanism trace")
        if flag in trace:
            check_mechanism(trace, flag)
    return trace


def validate(plan, work):
    preview = Controller(work).dry_run(plan)
    profiles, jobs = match(plan)
    frozen = plan["record"]["frozen_conditions"]
    sha = subprocess.check_output(["git", "--no-replace-objects", "rev-parse", "HEAD"],
                                  cwd=ROOT, text=True).strip()
    if not frozen["code_revision"] == plan["control_revision"] == "git:" + sha:
        raise ValueError("Pin both profiles and rules to the same revision (HEAD)")
    flags = profiles["challenger"].get("flags", {})
    if profiles["champion"].get("flags") or flags not in ({"joint_edits": True}, {"distinct_threats": True}):
        raise ValueError("Expected unflagged control and a single flag (joint_edits or distinct_threats)")

    flag = next(iter(flags))
    deadline = time.monotonic() + min(120, plan["budget"]["compute_seconds"])
    project = work / PROJECT
    snapshot(project, sha, sha, deadline)
    command = [os.environ["GODOT"], "--headless", "--path", str(project)]
    run(command + ["--import"], work, lambda: None, deadline)
    request = work / "profiles.json"
    request.write_bytes(encode(dict(profiles, seeds=frozen["seeds"])))

    def probe(index):
        output = work / f"probe-{index}.json"
        run(command + ["res://tools/research_preflight.tscn", "--", str(request), str(output)],
            work, lambda: None, deadline)
        return output.read_bytes()

    raw = probe(1)
    if raw != probe(2):
        raise ValueError("Non-reproducible opening decisions")
    evidence = json.loads(raw)
    rows = evidence["rows"]
    if [(r["seed"], r["seat"]) for r in rows] != list(jobs.values()):
        raise ValueError("Incomplete mirrored decisions")
    decisions = []
    for row in rows:
        control, trial = row["champion"], row["challenger"]
        check_trace(control, profiles["champion"])
        trace = check_trace(trial, profiles["challenger"])
        event = trace[flag]
        selection = "selected" if flag == "joint_edits" else "worst_for_selected"
        decisions.append(dict(seed=row["seed"], seat=row["seat"], start_sha256=row["start_sha256"],
                              eligible=event["eligible"], replaced=event["replaced"], reason=event["reason"],
                              changed_orders=control["actions"] != trial["actions"],
                              control_simulations=control["simulations"], trial_simulations=trial["simulations"],
                              generated=trace["generated"], considered=trace["considered"],
                              selected_rank=trace["selected_rank"], **{selection: event[selection]}))
    replacements = sum(r["replaced"] for r in decisions)
    return dict(preview, status="active" if replacements else "inactive", runs=2, flag=flag,
                revision=sha, profiles=profiles, engine=evidence["engine"], budget=plan["budget"],
                source=frozen["fixture_or_seed_source"], plan_sha256=digest(encode(plan)),
                evidence_sha256=digest(raw), replacements=replacements, decisions=decisions,
                changed_orders=sum(r["changed_orders"] for r in decisions))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            report = validate(json.loads(args.plan.read_text()), Path(tmp).resolve())
        print(json.dumps(report, sort_keys=True))
        sys.exit(0 if report["replacements"] else 2)
    except (ValueError, OSError, subprocess.SubprocessError, TypeError, KeyError) as error:
        sys.exit(f"Preflight failed: {error}")
