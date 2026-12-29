"""One supervised development match. Only trusted, reviewed local Git commits."""
from collections import Counter
from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import tempfile
import sys
import time
import uuid

import arena_comparison
import experiment_records as records
import handwritten_arena as arena
from research_recovery import Recovery
from research_resources import Admission, Conditions, Request

ROOT = Path(__file__).resolve().parents[2]
PROJECT = "hex-strategy-game"
POLICY = ["src/battle/ai/gameplay_ai.gd"] + [
    f"src/simulation/pure_state_{name}.gd" for name in
    ("opponent_response_search", "evaluator")
]
SIDES = ("terran", "zerg")
OUTCOME = dict(challenger="win", champion="loss", draw="draw", unresolved="unresolved")
FAMILIES = ("mixed_force", "hydra_crossfire", "medic_hold", "scout_kite",
            "worker_screen", "baneling_flank", "attrition", "fester_siege")
CAPS = (10, 11, 11, 12, 12, 10, 13, 17)


def encode(data):
    return json.dumps(data, sort_keys=True, allow_nan=False).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def experiment(state, exp):
    item = state["experiments"].get(exp)
    if not item:
        raise ValueError("Unknown experiment")
    return item


def local_conditions(root):
    # Successful sampling means the host is awake. Never assume idle time.
    supply = subprocess.check_output(["/usr/bin/pmset", "-g", "batt"], text=True,
                                     stderr=subprocess.DEVNULL, timeout=0.5).splitlines()[0]
    if supply not in ("Now drawing from 'AC Power'", "Now drawing from 'Battery Power'"):
        raise ValueError("Unknown power source")
    return Conditions(True, "Battery" in supply, False, shutil.disk_usage(root).free >= 2**30)


def match(plan, *, registry=None):
    if plan["stop_points"] != [plan["budget"]["games"]] or plan["allow_retry"]:
        raise ValueError("Supervised execution requires one stop and no automatic retries")
    record = plan["record"]
    if (record.get("run_binding") or record["raw_evidence"] or record["pipeline"]["cycles"]
            or record["promotion_gate"]["state"] != "not_assessed"):
        raise ValueError("Expected an unmeasured, unbound record")
    frozen = record["frozen_conditions"]
    source = frozen["fixture_or_seed_source"]
    if registry is None:
        if plan["pool"] != "development" or source not in ("balanced-seven", "arena-v4-other-public-openings"):
            raise ValueError("Expected registered public development openings")
        registry = {"datasets": []}
    purpose = {"development": "diagnosis", "validation": "selection"}[plan["pool"]]
    records.check_pools(record, registry, purpose)
    known = json.loads(Path(__file__).with_name("known_datasets.json").read_text())
    allowed = next(d["seeds"] for d in known["datasets"] + registry["datasets"] if d["source_id"] == source)
    seeds = frozen.get("seeds")
    if (not isinstance(seeds, list) or any(type(s) is not int or s not in allowed for s in seeds)
            or len(set(seeds))*2 != plan["budget"]["games"] or len(set(seeds)) != len(seeds)):
        raise ValueError("Expected distinct registered seeds matching game cap")
    if (frozen["rules_version"] != plan["control_revision"][4:]
            or frozen["execution"]["worker_count"] != 1
            or frozen["execution"]["decision_time_budget_ms"] != arena.TARGET_MS):
        raise ValueError("Control rules and single local worker required")
    profiles = {}
    for role, field in (("champion", "handwritten_evaluator"), ("challenger", "challenger")):
        profile = json.loads(frozen[field]["configuration"])
        if (not isinstance(profile, dict) or set(profile) - {"name", "own", "replies", "flags"}
                or not isinstance(profile.get("name"), str) or not profile["name"]
                or any(type(profile.get(k)) is not int or not 1 <= profile[k] <= 8 for k in ("own", "replies"))
                or not isinstance(profile.get("flags", {}), dict)
                or set(profile.get("flags", {})) - {"joint_edits", "distinct_threats", "selective_depth"}
                or any(type(v) is not bool for v in profile.get("flags", {}).values())
                or frozen[field] != arena.identity(profile)):
            raise ValueError("Invalid handwritten identity or search budget")
        profiles[role] = profile
    control, trial = profiles["champion"], profiles["challenger"]
    if (plan["opponents"] != [control["name"] + "@" + plan["control_revision"]]
            or control.get("flags", {}).get("selective_depth", False) != trial.get("flags", {}).get("selective_depth", False)
            or control["name"] == trial["name"] or any(control[k] != trial[k] for k in ("own", "replies"))):
        raise ValueError("Expected pinned control opponent with equal work limits")
    return profiles, paired_jobs(seeds)


def paired_jobs(seeds):
    return {f"{FAMILIES[s%8]}-s{s}-challenger-{side}": (s, side) for s in seeds for side in SIDES}


def remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise ValueError("attempt_seconds")
    return seconds


def snapshot(project, rules, challenger, deadline):
    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT,
                                       stderr=subprocess.DEVNULL, timeout=min(10, remaining(deadline)))

    # Extract tracked inputs only. No editor cache, untracked resources or local credentials.
    for sha in (rules, challenger):
        if git("rev-parse", "--verify", sha + "^{commit}").decode().strip() != sha:
            raise ValueError("Not a pinned commit")
        if re.search(rb"^(120000|160000) ", git("ls-tree", "-r", sha, PROJECT), re.M):
            raise ValueError("Unsupported project links")
    changed = git("diff", "--no-renames", "--name-only", rules, challenger, "--", PROJECT).decode().splitlines()
    if set(changed) - {PROJECT + "/" + path for path in POLICY[1:]}:
        raise ValueError("Incompatible rules or non-policy change")
    subprocess.run(["tar", "-xf", "-", "-C", str(project.parent)], check=True,
                   input=git("archive", rules, PROJECT), timeout=min(10, remaining(deadline)))
    if 'args.has("research-side")' not in (project / "tools/ai_arena.gd").read_text():
        raise ValueError("Control lacks single-game Arena support")
    # Give the trial its own preload graph. Rules, observation and resolution stay shared.
    trial = project / "trial"
    trial.mkdir()
    for path in POLICY:
        script = git("show", challenger + ":" + PROJECT + "/" + path).decode()
        script = re.sub(r"^class_name \w+$", "", script, flags=re.M)
        for dependency in POLICY:
            script = script.replace("res://" + dependency, "res://trial/" + Path(dependency).name)
        (trial / Path(path).name).write_text(script)


def run(command, work, poll, deadline, launch=None):
    poll()
    log = work / "output.log"
    env = {"HOME": str(work), "PATH": os.defpath, "XDG_DATA_HOME": str(work / "data"),
           "XDG_CONFIG_HOME": str(work / "config"), "XDG_CACHE_HOME": str(work / "cache")}
    # CLOCK_MONOTONIC has the same epoch across processes on macOS and Linux.
    cutoff = time.clock_gettime(time.CLOCK_MONOTONIC) + remaining(deadline)
    supervisor = Path(__file__).with_name("research_supervisor.py")
    with log.open("w") as out, subprocess.Popen(
            [sys.executable, "-I", "-S", supervisor, str(cutoff), *command],
            cwd=work, env=env, start_new_session=True, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=out) as process:
        try:
            if process.stdout.readline() == b"started\n" and launch:
                launch()
            while process.poll() is None:
                try:
                    process.wait(timeout=0.75)
                except subprocess.TimeoutExpired:
                    poll()
        finally:
            process.stdin.close()
    remaining(deadline)
    if "SCRIPT ERROR" in log.read_text():
        raise ValueError("Godot execution failed: SCRIPT ERROR")
    if process.returncode:
        raise ValueError(f"Godot execution failed: exit {process.returncode}")


def store(controller, exp, attempt, data, kind):
    payload = encode(data)
    sha = digest(payload)
    folder = controller.root / "artifacts" / attempt
    if folder.is_symlink() or folder.parent.is_symlink():
        raise ValueError("Unsafe artifact path")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (folder / sha).open("xb") as file:
        file.write(payload)
        file.flush()
        os.fsync(file.fileno())
    Recovery(controller).register(exp, attempt, sha, kind)
    return sha


def read(controller, attempt, sha):
    folder = controller.root / "artifacts" / attempt
    path = folder / sha
    if path.resolve() != controller.root.resolve() / "artifacts" / attempt / sha or not path.is_file():
        raise ValueError("Missing or unsafe evidence")
    data = path.read_bytes()
    if digest(data) != sha:
        raise ValueError("Evidence digest mismatch")
    return json.loads(data)


def verify_outcome(game, trace, *, legacy_screen=False):
    winner = game["winner_agent"]
    unresolved = winner == "unresolved"
    reason = game["termination_reason"]
    final = trace["history"][-1]
    alive = game.get("final_alive_counts")
    if (not isinstance(alive, dict)
            or any(type(alive.get(s)) is not int or alive[s] < 0 for s in SIDES)
            or final.get("alive_after", alive) != alive):
        raise ValueError("Invalid survivor evidence")
    survivors = [seat for seat in SIDES if alive[seat]]
    if reason == "elimination":
        if len(survivors) > 1 or game["winner_group"] != next(iter(survivors), ""):
            raise ValueError("Invalid elimination result")
    elif reason != "simultaneous_command_hex_capture" and len(survivors) != 2:
        raise ValueError("Missing elimination")
    if "command_hex_capture_completed" in final:
        flags = final["command_hex_capture_completed"]
        if not isinstance(flags, dict) or any(type(flags.get(s)) is not bool for s in SIDES):
            raise ValueError("Invalid capture evidence")
        captured = [s for s in SIDES if flags[s]]
        if ((len(captured) == 2) != (reason == "simultaneous_command_hex_capture")
                or (reason == "command_hex_capture" and captured != [game["winner_group"]])
                or (unresolved and captured)):
            raise ValueError("Inconsistent capture result")
    if (trace.get("termination_reason", reason if legacy_screen else None) != reason
            or (reason == "simultaneous_command_hex_capture" and winner != "draw")
            or (reason == "command_hex_capture" and winner not in arena.ROLES)
            or game["status"] != ("turn_limit" if unresolved else "terminal")
            or (unresolved and (game["termination_reason"] != "turn_limit"
                                or game["turns_played"] != game["max_turns"]))
            or (not unresolved and game["termination_reason"] not in
                ("elimination", "command_hex_capture", "simultaneous_command_hex_capture"))
            or game["winner_group"] != (game[winner + "_group"] if winner in arena.ROLES else "")
            or any(type(ms) not in (int, float) or not math.isfinite(ms) or ms < 0
                   for row in trace["decision_times_ms"] for ms in row.values())
            or any(type(t[f"{seat}_search_simulations"]) is not int or t[f"{seat}_search_simulations"] < 0
                   for seat in SIDES for t in trace["history"])):
        raise ValueError("Invalid outcome or search evidence")

def verify(plan, game_id, manifest, trace):
    return verify_match(plan, match(plan), game_id, manifest, trace)


def verify_match(plan, matched, game_id, manifest, trace):
    profiles, games = matched
    seed, side = games[game_id]
    frozen = plan["record"]["frozen_conditions"]
    metrics = arena.verified_run(profiles, manifest, [trace], frozen["code_revision"][4:],
                                 frozen["rules_version"], [(seed, side)])
    game, = manifest["games"]
    pair = game_id.split("-challenger-")[0]
    verify_outcome(game, trace)
    if (game["game_id"] != game_id or game["pair_id"] != pair or trace["pair_id"] != pair
            or game["base_scenario_id"] != FAMILIES[seed%8] or game["max_turns"] != CAPS[seed%8]
            or game["turns_played"] > game["max_turns"] or manifest["preset"] != "validation"
            or game["map_profile"] != "compact_v1" or manifest["games_requested"] != 1
            or any(not re.fullmatch("[0-9a-f]{64}", game[k]) for k in ("start_sha256", "final_sha256"))):
        raise ValueError("Invalid Arena provenance")
    return dict(game, metrics=metrics)


def complete(plan, games, started_at, elapsed, *, ended=None):
    record = deepcopy(plan["record"])
    ended = ended or arena.now()
    counts = Counter(OUTCOME[g["winner_agent"]] for g in games)
    resolved = len(games) - counts["unresolved"]
    points = counts["win"] + counts["draw"]/2
    # Both seats share one opening. Count it once, even when both games cap.
    scores = Counter()
    for game in games:
        scores[game["pair_id"]] += {"challenger": 0.5, "draw": 0.25}.get(game["winner_agent"], 0)
    n = len(scores)
    uncertainty = dict(unit="opening", n=n, status="descriptive" if n > 1 else "insufficient_sample",
                       caps_as_losses_standard_error=statistics.stdev(scores.values())/math.sqrt(n) if n > 1 else None)
    metrics = dict(uncertainty=uncertainty, counts=dict(counts), resolved=resolved, score=points/resolved if resolved else None,
                   caps_as_losses=points/len(games), games=games, incremental_usd=0)
    label = plan["pool"].capitalize()
    cycle = dict(cycle_id="local", started_at=started_at, ended_at=ended,
                 elapsed_seconds=elapsed, data_volume={"games": len(games)}, diagnostics=dict(counts=counts),
                 interim_result=label + " only")
    record["pipeline"].update(started_at=started_at, ended_at=ended, total_experiment_elapsed_seconds=elapsed,
                              candidate_pipeline_elapsed_seconds=0, final_evaluation_elapsed_seconds=elapsed,
                              cycles=[cycle])
    reason = label + " openings cannot confirm promotion."
    record["promotion_gate"].update(state="diagnostic_only", eligibility_assessment={
        "eligible": False, "blocking_reasons": [reason],
        "checks": [dict(check_id="purpose", passed=False, detail=reason)],
        "outcome_checks": [dict(check_id="matched", passed=True, detail="Both seats completed.")],
    })
    record.update(status="completed", evidence_quality="reproducible_raw_output",
                  measurements=[dict(measurement_id=plan["pool"], recorded_at=ended, raw_metrics=metrics)],
                  raw_evidence=[dict(reference=g["replay"], description=g["game_id"]) for g in games],
                  interpretation=label + " only. Strength inconclusive.",
                  next_decision="Inspect matched losses and latency. Keep defaults.")
    return records.validate_record(record)


def private_root(controller):
    root = controller.root.resolve()
    if (controller.root.is_symlink() or root.stat().st_mode & 0o077
            or any((d / ".git").exists() for d in (root, *root.parents))
            or (root / "artifacts").is_symlink()):
        raise ValueError("Expected a private controller root outside Git")



def execute(controller, exp, godot, probe):
    private_root(controller)
    state = controller.status()
    if state.get("simulation"):
        raise ValueError("Execution unavailable in simulations")
    item = experiment(state, exp)
    plan, attempt = item["plan"], item["attempt_id"]
    profiles, jobs = match(plan)
    frozen = plan["record"]["frozen_conditions"]
    rules, challenger = frozen["rules_version"], frozen["code_revision"][4:]
    if state["mode"] != "running" or attempt != exp + ":1":
        raise ValueError("Expected running controller and fresh attempt")
    admission = Admission(controller.root, probe=probe or (lambda: local_conditions(controller.root)))
    cap = plan["budget"]["compute_seconds"]
    worker = uuid.uuid4().hex
    games = []
    used = 0
    failed = True

    def poll():
        # Reserve margin for the bounded probe, process termination and settlement.
        if time.monotonic() - start >= cap - 3:
            raise ValueError("attempt_seconds")
        reason = admission.poll(attempt, games=used)
        if reason and not (reason == "attempt_games" and used == len(jobs)):
            raise ValueError(reason)

    def launch():
        nonlocal used
        used += 1
        poll()

    admission.reserve(Request(exp, attempt, cap, len(jobs), 0))
    start = time.monotonic()
    started_at = arena.now()
    deadline = start + cap - 2
    try:
        recovery = Recovery(controller)
        recovery.assign(exp, attempt, worker, list(jobs))
        poll()
        with tempfile.TemporaryDirectory(dir=controller.root) as tmp:
            work = Path(tmp).resolve()
            project = work / PROJECT
            snapshot(project, rules, challenger, deadline)
            command = [shutil.which(godot) or godot, "--headless", "--path", str(project)]
            run(command + ["--import"], work, poll, deadline)
            for game_id, (seed, side) in jobs.items():
                out = work / game_id
                out.mkdir()
                path = out / "plan.json"
                path.write_bytes(encode(dict(profiles, seeds=[seed])))
                run(command + ["res://tools/ai_arena.tscn", "--", "--local-plan=" + str(path),
                               "--out=" + str(out), "--research-side=" + side,
                               "--rules-version=" + rules, "--code-revision=" + challenger], work, poll, deadline, launch)
                manifest = json.loads((out / "manifest.json").read_text())
                trace = json.loads((out / "traces.jsonl").read_text())
                game = verify(plan, game_id, manifest, trace)
                if side == "zerg":
                    arena_comparison.verify_pair(games[-1], game)
                sha = store(controller, exp, attempt, dict(manifest=manifest, trace=trace), "trace")
                game.update(attempt=attempt, replay=sha)
                receipt = dict(game_id=game_id, outcome=OUTCOME[game["winner_agent"]], sha256=sha)
                recovery.reconcile(exp, attempt, {worker}, [receipt])
                games.append(game)
        poll()
        record = complete(plan, games, started_at, time.monotonic()-start)
        sha = store(controller, exp, attempt, dict(record=record, plan_sha256=digest(encode(plan))), "important")
        controller.link_evidence(exp, attempt, "arena:" + sha, "Verified paired results")
        failed = False
    except subprocess.SubprocessError as error:
        raise ValueError("Revision extraction or execution failed") from error
    finally:
        elapsed = max(1, math.ceil(time.monotonic()-start))
        admission.finish(attempt, seconds=elapsed, games=used, failed=failed or elapsed > cap,
                         settle_overrun=True)
        if elapsed > cap:
            raise ValueError("attempt_seconds")
    return report(controller, exp)


def report(controller, exp):
    private_root(controller)
    state = controller.status()
    item = experiment(state, exp)
    plan, attempt = item["plan"], item["attempt_id"]
    _, jobs = match(plan)
    receipts = {}
    for event in state["events"]:
        if event["action"] == "recovery" and event["attempt_id"] == attempt:
            receipts.update(event["data"].get("results", {}))
    refs = [v[6:] for v in item["evidence"] if re.fullmatch("arena:[a-f0-9]{64}", v)]
    accounting = [e for e in state["events"] if e.get("attempt") == attempt]
    finish = next((e for e in accounting if e["action"] == "finish"), None)
    if not finish or finish["failed"]:
        games = []
        for game_id, receipt in receipts.items():
            data = read(controller, attempt, receipt["sha256"])
            game = verify(plan, game_id, data["manifest"], data["trace"])
            if OUTCOME[game["winner_agent"]] != receipt["outcome"]:
                raise ValueError("Inconsistent receipt")
            games.append(dict(game, attempt=attempt, replay=receipt["sha256"]))
        record = deepcopy(plan["record"])
        if finish:
            record.update(status="invalidated", invalidation_reason="Arena attempt failed or stopped.")
        elif any(e["action"] == "reserve" for e in accounting):
            record.update(status="in_progress")
        return dict(record=records.validate_record(record), games=games)
    if len(refs) != 1 or finish["games"] != len(jobs):
        raise ValueError("Expected one complete Arena manifest")
    data = read(controller, attempt, refs[0])
    record = records.validate_record(data["record"])
    games = record["measurements"][0]["raw_metrics"]["games"]
    if (data["plan_sha256"] != digest(encode(plan)) or record["experiment_id"] != exp
            or record["frozen_conditions"] != plan["record"]["frozen_conditions"]
            or [g["game_id"] for g in games] != list(jobs)
            or any(g["attempt"] != attempt or receipts[g["game_id"]]["sha256"] != g["replay"]
                   or receipts[g["game_id"]]["outcome"] != OUTCOME[g["winner_agent"]] for g in games)):
        raise ValueError("Evidence plan mismatch")
    for first, second in zip(games[::2], games[1::2]):
        arena_comparison.verify_pair(first, second)
    return dict(record=record, games=games, sha256=refs[0])


def replay(controller, exp, game_id):
    item = experiment(controller.status(), exp)
    game, = [g for g in report(controller, exp)["games"] if g["game_id"] == game_id]
    data = read(controller, game["attempt"], game["replay"])
    verified = verify(item["plan"], game_id, data["manifest"], data["trace"])
    if dict(verified, attempt=game["attempt"], replay=game["replay"]) != game:
        raise ValueError("Inconsistent replay")
    return data["trace"]
