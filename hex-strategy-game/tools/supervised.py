"""Preview or execute one explicitly approved local supervised arm."""
import argparse
import json
import math
import shutil
import os
import tempfile
import time
from pathlib import Path
import subprocess
import uuid

import arena_comparison
import mirrored_report
import research_execution as arena
from research_controller import Controller, _checksum
from research_iteration import protect_validation
from research_recovery import Recovery
from research_resources import Admission
from supervised_plans import resolve, match, targets
from supervised_evidence import inventory, persist_record, verify, verify_record


def checkout(spec):
    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=arena.ROOT,
                                       text=True, timeout=10).strip()
    if (Path(git("rev-parse", "--show-toplevel")).resolve() != arena.ROOT.resolve()
            or git("rev-parse", "HEAD") != spec["checkout"]
            or git("status", "--porcelain", "--untracked-files=no")):
        raise ValueError("Expected clean pinned checkout")
    old, new = spec["control"], spec["challenger"]
    for sha in {old, new}:
        if git("rev-parse", "--verify", sha + "^{commit}") != sha:
            raise ValueError("Missing policy commit")
        scripts = set(git("ls-tree", "--name-only", sha + ":" + arena.PROJECT + "/tools").splitlines())
        if not {"vanguard_depth.gd", "vanguard_track.gd", "vanguard_development.gd"} <= scripts:
            raise ValueError("Pinned source lacks the Vanguard development adapter")
    if old != new:
        changed = git("diff", "--no-renames", "--name-only", old, new, "--", arena.PROJECT).splitlines()
        if [p for p in changed if not p.startswith(arena.PROJECT + "/tests/")] != [
                arena.PROJECT + "/tools/vanguard_depth.gd"]:
            raise ValueError("Expected isolated depth change")


def comparison_conditions(plan):
    frozen = plan["record"]["frozen_conditions"]
    profiles, _ = match(plan)
    limits = profiles["challenger"]
    return dict(rules_version=frozen["rules_version"], opponent=profiles["champion"]["name"],
                opponent_revision=plan["control_revision"][4:], own=limits["own"], replies=limits["replies"],
                decision_time_budget_ms=frozen["execution"]["decision_time_budget_ms"])


def mirrored(history, plan, games):
    frozen = plan["record"]["frozen_conditions"]
    batch = dict(schema=1, protected_set="track-a-v1", pool="development", conditions=comparison_conditions(plan),
                 policy_revision=frozen["code_revision"][4:],
                 games=[dict(scenario_seed=g["scenario_seed"], challenger_group=g["challenger_group"],
                             opening_sha256=g["start_sha256"], receipt_sha256=g["replay"], verified=True,
                             status=g["status"], outcome=arena.OUTCOME[g["winner_agent"]]) for g in games])
    if history is None:
        return dict(allow_progression=False, errors=["Missing reviewed mirrored history"])
    result = mirrored_report.check(history, batch)
    if not result["errors"]:
        history["batches"].append(batch)
    return result


def preview(controller, spec, plans, live_workers=None):
    state = controller.read_snapshot() if controller.history.exists() else None
    journal = _checksum(state["events"]) if state else None
    arms = [dict(experiment_id=p["record"]["experiment_id"], unstarted=list(match(p)[1])) for p in plans]
    queued = state and any(a["experiment_id"] in state["experiments"] for a in arms)
    path = controller.root / "mirrored-history.json"
    baseline = None
    if spec["schema"] == 2:
        if queued:
            first = next((e for e in state["events"] if e["action"] == "queue"
                          and e["experiment_id"] == arms[0]["experiment_id"]), {})
            baseline = first.get("mirrored_history")
        elif path.exists():
            baseline = mirrored_report.read(path)
        if baseline is not None:
            mirrored_report.high_water(baseline)
    # Rebuild in frozen roster order, independently of later history file edits.
    history = dict(schema=1, batches=list(baseline["batches"])) if baseline else None
    verified = 0
    step = arms[0]["experiment_id"]
    complete = False
    if queued:
        if spec["schema"] == 2 and any(e.get("supervised") != spec for e in state["events"]
                if e["action"] == "queue" and e["experiment_id"] in {a["experiment_id"] for a in arms}):
            raise ValueError("Supervised source mismatch")
        recovery = Recovery(controller).preview(plans, live_workers=live_workers)
        if recovery["journal_sha256"] != journal:
            raise ValueError("Journal changed")
        arms = recovery["arms"]
        step = None
        ready = True
        accepted = True
        for arm, plan in zip(arms, plans):
            games = inventory(controller, state, arm, plan)
            arm["verified"] = len(games)
            verified += len(games)
            arm["expected"] = plan["budget"]["games"]
            arm["outcomes"] = {g["game_id"]: arena.OUTCOME[g["winner_agent"]] for g in games}
            finish = next((e for e in state["events"] if e["action"] == "finish"
                           and e["attempt"] == arm["attempt_id"]), None)
            arm["complete"] = bool(finish and not finish["failed"] and len(games) == arm["expected"]
                                   and finish["games"] == sum(g["attempt"] == arm["attempt_id"] for g in games))
            if arm["complete"] and spec["schema"] == 2:
                arm["complete"] = verify_record(controller, state, arm, games)
                arm["needs_finalization"] = not arm["complete"]
            if arm["complete"]:
                if spec["schema"] == 1:
                    for left, right in zip(games[::2], games[1::2]):
                        arena_comparison.verify_pair(left, right)
                arm["accepted"] = "unresolved" not in arm["outcomes"].values()
                if "diagnostic" in arm["experiment_id"] and spec["schema"] == 2:
                    arm["targets"] = targets(spec["kind"], games)
                    arm["mirrored"] = mirrored(history, plan, games)
                    arm["accepted"] = arm["targets"] and arm["mirrored"]["allow_progression"]
                accepted = accepted and arm["accepted"]
            elif ready and accepted and (arm["unstarted"] or arm["approval_sha256"]):
                step = arm["experiment_id"]
            ready = ready and arm["complete"]
        complete = ready
    scope = _checksum([str(controller.root.resolve()), journal, spec, plans, step, baseline])
    return dict(mirrored_history=baseline, verified=verified, complete=complete, plans=plans, arms=arms,
                expected=sum(p["budget"]["games"] for p in plans),
                mode=state["mode"] if state else None, next=step, scope=scope, journal=journal)


def reserve(controller, report, admission, worker, spec):
    plans = report["plans"]

    def authorize(state):
        if (state["mode"] != "paused" or state.previous != "running" or state.get("simulation")
                or state.get("schedule") or _checksum(state["events"]) != report["journal"]):
            raise ValueError("Expected unchanged paused local controller")
        if report["arms"][0]["experiment_id"] not in state["experiments"]:
            baseline = report["mirrored_history"]
            if not baseline or mirrored_report.high_water(baseline)[0] != comparison_conditions(plans[0]):
                raise ValueError("Expected compatible reviewed mirrored history")
            fresh = {s for p in plans if "diagnostic" not in p["record"]["experiment_id"]
                     for s in p["record"]["frozen_conditions"]["seeds"]}
            if any(fresh.intersection(item["plan"]["record"]["frozen_conditions"].get("seeds", []))
                   for item in state["experiments"].values()):
                raise ValueError("Development opening already used")
            for plan in plans:
                exp = plan["record"]["experiment_id"]
                protect_validation(state, plan)
                state._append("queue", "Frozen supervised roster", experiment_id=exp,
                              attempt_id=exp + ":1", plan=plan, supervised=spec,
                              mirrored_history=report["mirrored_history"] if plan is plans[0] else None)
        exp = report["next"]
        plan = state["experiments"][exp]["plan"]
        return exp, list(match(plan)[1]), plan["budget"]["compute_seconds"]

    return Recovery(controller).supervised_assignment(admission, worker, authorize)


def execute(controller, job, admission, worker):
    start = time.monotonic()
    exp, attempt, cap = job["experiment_id"], job["attempt_id"], job["seconds"]
    deadline = start + cap - 2
    used = 0
    failed = True

    def poll():
        arena.remaining(deadline)
        reason = admission.poll(attempt, games=used)
        if reason and not (reason == "attempt_games" and used == len(job["games"])):
            raise ValueError(reason)

    def launch():
        nonlocal used
        used += 1
        poll()

    try:
        plan = job["plan"]
        frozen = plan["record"]["frozen_conditions"]
        sha = frozen["code_revision"][4:]
        poll()
        with tempfile.TemporaryDirectory(dir=controller.root) as tmp:
            work = Path(tmp).resolve()
            project = work / arena.PROJECT
            arena.snapshot(project, sha, sha, deadline)
            engine = os.environ.get("GODOT") or shutil.which("godot") or "/Applications/Godot.app/Contents/MacOS/Godot"
            command = [str(Path(engine).resolve()), "--headless", "--path", str(project)]
            arena.run(command + ["--import"], work, poll, deadline)
            profiles, jobs = match(plan)
            for gid in job["games"]:
                seed, side = jobs[gid]
                out = work / gid
                out.mkdir()
                path = out / "plan.json"
                path.write_bytes(arena.encode(dict(profiles, seeds=[seed])))
                arena.run(command + ["res://tools/ai_arena.tscn", "--", "--local-plan=" + str(path),
                                     "--out=" + str(out), "--research-side=" + side,
                                     "--rules-version=" + frozen["rules_version"], "--code-revision=" + sha],
                          work, poll, deadline, launch)
                manifest = mirrored_report.read(out / "manifest.json")
                trace = mirrored_report.read(out / "traces.jsonl")
                game = verify(plan, gid, manifest, trace)
                digest = arena.store(controller, exp, attempt, dict(manifest=manifest, trace=trace), "trace")
                receipt = dict(game_id=gid, outcome=arena.OUTCOME[game["winner_agent"]], sha256=digest)
                Recovery(controller).reconcile(exp, attempt, {worker}, [receipt])
            poll()
            failed = False
    finally:
        seconds = max(1, math.ceil(time.monotonic() - start))
        admission.finish(attempt, seconds=seconds, games=used, failed=failed or seconds > cap,
                         settle_overrun=True)
        if seconds > cap:
            raise ValueError("attempt_seconds")


def main(args, *, probe=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--report", action="store_true", help="Require a complete verified roster")
    parser.add_argument("--finalize", help="Link one settled Experiment record without launching games")
    parser.add_argument("--step")
    parser.add_argument("--approve")
    parser.add_argument("--workers-absent", action="store_true", help="Attest all prior workers have exited")
    parser.add_argument("--replacement", help="Separate owner approval for the exact missing IDs")
    options = parser.parse_args(args)
    controller = Controller(options.root)
    try:
        spec = mirrored_report.read(options.plan)
        plans = resolve(spec)
        live = set() if options.workers_absent else None
        report = preview(controller, spec, plans, live)
        if options.finalize is not None:
            arm = next((a for a in report["arms"] if a["experiment_id"] == options.finalize), None)
            if (spec["schema"] != 2 or not arm or "needs_finalization" not in arm
                    or options.report or options.step or options.approve or options.replacement or options.workers_absent):
                raise ValueError("Expected one settled supervised arm")
            if arm["needs_finalization"]:
                arena.private_root(controller)
                persist_record(controller, plans, options.finalize)
                report = preview(controller, spec, plans)
        elif options.step or options.approve or options.replacement:
            if (options.report or spec["schema"] != 2 or not report["journal"] or not options.step
                    or options.step != report["next"] or options.approve != report["scope"]):
                raise ValueError("Expected current v2 step approval")
            arena.private_root(controller)
            checkout(spec)
            admission = Admission(controller.root, probe=probe or (lambda: arena.local_conditions(controller.root)))
            worker = uuid.uuid4().hex
            requested = next(a for a in report["arms"] if a["experiment_id"] == options.step)
            if requested.get("approval_sha256") != options.replacement:
                raise ValueError("Expected separate replacement approval")
            if options.replacement:
                reservation = Recovery(controller).replacement(plans, options.step, live_workers=live,
                    approved_sha256=options.replacement, admission=admission, worker=worker)
            else:
                reservation = reserve(controller, report, admission, worker, spec)
            failure = None
            try:
                with reservation as job:
                    execute(controller, job, admission, worker)
                persist_record(controller, plans, options.step)
            except (ValueError, KeyError, TypeError, OSError, IndexError, subprocess.SubprocessError) as error:
                failure = error
            report = preview(controller, spec, plans)
            settled = next(a for a in report["arms"] if a["experiment_id"] == options.step)
            if failure or not settled.get("accepted") or report["mode"] != "paused":
                print(json.dumps(dict(report, error=str(failure or "Incomplete, stopped or acceptance checks blocked"))))
                return 1
        print(json.dumps(report))
        if options.report and not report["complete"]:
            return 1
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print(json.dumps(dict(error=str(error))))
        return 1
    return 0
