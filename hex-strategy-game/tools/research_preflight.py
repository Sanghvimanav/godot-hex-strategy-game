"""Offline activation check for one local, supervised development plan."""
import argparse
import json
import os
import time
from pathlib import Path
import subprocess
import sys
import tempfile

from research_controller import Controller
from research_execution import PROJECT, ROOT, digest, encode, match, run, snapshot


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
        event = trial["trace"][flag]
        decisions.append(dict(seed=row["seed"], seat=row["seat"], start_sha256=row["start_sha256"],
                              eligible=event["eligible"], replaced=event["replaced"], reason=event["reason"],
                              changed_orders=control["actions"] != trial["actions"],
                              control_simulations=control["simulations"], trial_simulations=trial["simulations"]))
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
