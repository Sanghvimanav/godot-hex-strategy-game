"""Private one-use local confirmation. Trust evaluator inputs, never candidate claims."""
from contextlib import closing
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import platform
import re
import sqlite3
import subprocess
import time

import full_game_gate as gate
import handwritten_arena as arena


def local_conditions(plan, revision, source):
    """Freeze observed runtime details for private confirmation only."""
    frozen = arena.local_conditions(plan, revision, source)
    system = platform.system()
    if system == "Darwin":
        cpu = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True, timeout=5).strip()
    elif system == "Linux":
        models = {line.partition(":")[2].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                  if line.partition(":")[0].strip() == "model name"}
        cpu = ", ".join(sorted(models))
    else:
        raise ValueError("cannot verify CPU model on this platform")
    engine = subprocess.check_output(["godot", "--version"], text=True, timeout=5).strip()
    if not cpu or not re.fullmatch(r"4\.6(?:\.\d+)?\.stable\.[\w.-]+\.[0-9a-f]{9,40}", engine):
        raise ValueError("require observed CPU model and exact Godot 4.6 stable build")
    frozen["execution"].update(cpu_model=cpu, godot_version=engine)
    return frozen


def run(record, registry, root, *, owner, screen, audit, suite=None):
    record, registry, owner = deepcopy((record, registry, owner))
    frozen = record["frozen_conditions"]
    plan = frozen["plan"]
    if not owner:
        raise ValueError("external owner approval required")
    approval = dict(approved_version=owner.get("version"),
                    approved_conditions_sha256=owner.get("conditions_sha256"))
    gate.preflight(record, registry, **approval)
    if (not screen or owner["reviewed_screen"] != screen
            or screen["selection"] != "qualified" or screen["specialist_review"] != "cleared"
            or screen["code_revision"] != frozen["code_revision"]
            or screen["challenger"] != plan["challenger"]):
        raise ValueError("no qualified, screened candidate")
    if (suite is None or not callable(getattr(suite, "inspect", None))
            or not callable(getattr(suite, "play", None)) or not callable(audit)):
        raise ValueError("no approved full-game runner or audit")
    revision = arena.clean_revision()
    observed = local_conditions(plan, revision, frozen["fixture_or_seed_source"])
    if observed != frozen or gate.conditions_digest({"frozen_conditions": observed}) != owner["conditions_sha256"]:
        raise ValueError("incompatible checkout or execution conditions")
    benchmark = suite.inspect()
    if (not isinstance(benchmark, dict) or benchmark != owner.get("suite")
            or set(benchmark) != {"benchmark", "map_profile", "arena_suite_version"}
            or benchmark["benchmark"] != gate.SNAPSHOT["benchmark"]
            or type(benchmark["arena_suite_version"]) is not int or benchmark["arena_suite_version"] <= 0
            or not isinstance(benchmark["map_profile"], str)
            or benchmark["map_profile"].lower().strip().startswith(("compact", "micro", "legacy"))
            or not benchmark["map_profile"].strip()):
        raise ValueError("unapproved suite")
    _consume(root, registry, frozen, owner["claim_id"])
    return _measure(record, registry, root, owner, audit, suite, approval)


def _consume(root, registry, frozen, claim):
    if not isinstance(claim, str) or not claim.strip() or arena.PROJECT.parent in (root.resolve(), *root.resolve().parents):
        raise ValueError("require owner claim ID and evaluator storage outside the checkout")
    plan = frozen["plan"]
    source = frozen["fixture_or_seed_source"]
    dataset = next(d for d in registry["datasets"] if d["source_id"] == source)
    keys = ["claim:" + claim, "pool:" + source] + [f"seed:{seed}" for seed in plan["seeds"]]
    keys.extend("trace:" + t.lower() for t in dataset.get("trace_sha256", []))
    # Commit before starting Godot. Never release after a partial run or crash.
    with closing(sqlite3.connect(root / "consumed.sqlite")) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS claims (key TEXT PRIMARY KEY)")
            try:
                db.executemany("INSERT INTO claims VALUES (?)", [(key,) for key in keys])
            except sqlite3.IntegrityError as exc:
                raise ValueError("pool or opening already consumed") from exc


def _measure(record, registry, root, owner, audit, suite, approval):
    frozen = record["frozen_conditions"]
    plan = frozen["plan"]
    revision = frozen["rules_version"]
    out = root.resolve() / owner["conditions_sha256"]
    out.mkdir(mode=0o700)
    (out / "freeze.json").write_text(json.dumps(dict(record=record, registry=registry, owner=owner)))
    starts = {}
    rows = []
    times = {role: [] for role in arena.ROLES}
    start = time.monotonic()
    stop = "sample_cap"
    try:
        for seed in plan["seeds"]:
            for repeat in range(plan["repeats"]):
                folder = out / str(len(rows) // 2)
                folder.mkdir()
                path = folder / "plan.json"
                path.write_text(json.dumps(dict(plan, seeds=[seed], game_cap=2, repeats=1)))
                remaining = plan["seconds_cap"] - (time.monotonic() - start)
                if remaining <= 0:
                    raise subprocess.TimeoutExpired("arena", 0)
                with (folder / "process.log").open("w") as log:
                    manifest, traces = suite.play(path, folder, "godot", revision, remaining, log)
                if time.monotonic() - start > plan["seconds_cap"]:
                    raise subprocess.TimeoutExpired("arena", remaining)
                (folder / "manifest.json").write_text(json.dumps(manifest, allow_nan=False))
                (folder / "traces.jsonl").write_text("".join(json.dumps(t, allow_nan=False) + "\n" for t in traces))
                observed = local_conditions(plan, arena.clean_revision(), frozen["fixture_or_seed_source"])
                if observed != frozen or suite.inspect() != owner["suite"]:
                    raise ValueError("execution or suite changed during confirmation")
                rows.extend(_pair(seed, repeat, manifest, traces, observed, owner["suite"], starts))
                for game, trace in zip(manifest["games"], traces):
                    for role, samples in times.items():
                        samples.extend(turn[game[role + "_group"]] for turn in trace["decision_times_ms"])
    except subprocess.TimeoutExpired:
        stop = "seconds_cap"
    elapsed = time.monotonic() - start
    safeguards = audit(deepcopy(rows))
    report = gate.review(record, registry, rows, safeguards, **approval)
    report["timing"] = {}
    for role, samples in times.items():
        samples.sort()
        n = len(samples)
        report["timing"][role] = dict(decisions=n, p50_ms=samples[(n-1)//2] if n else None,
                                     p95_ms=samples[(95*n-1)//100] if n else None,
                                     misses=sum(t > arena.TARGET_MS for t in samples))
    report.update(stop=stop, elapsed_seconds=elapsed, incremental_usd=0, games=rows, safeguards=safeguards)
    (out / "report.json").write_text(json.dumps(report, allow_nan=False))
    return report


def _verify_termination(game, history):
    cap = game["max_turns"]
    if type(cap) is not int or len(history) > cap or type(game["turns_played"]) is not int:
        raise ValueError("invalid turn cap")
    for index, turn in enumerate(history, 1):
        counts = turn.get("alive_after", {})
        flags = turn.get("command_hex_capture_completed", {})
        if any(type(counts.get(f)) is not int or counts[f] < 0 or type(flags.get(f)) is not bool
               for f in gate.FACTIONS):
            raise ValueError("missing or invalid terminal evidence")
        survivors = [f for f in gate.FACTIONS if counts[f]]
        captures = [f for f in gate.FACTIONS if flags[f]]
        # Match PureStateCommandHexRules, including elimination before a single capture.
        if len(captures) == 2:
            reason, winner = "simultaneous_command_hex_capture", ""
        elif len(survivors) < 2:
            reason, winner = "elimination", survivors[0] if survivors else ""
        elif captures:
            reason, winner = "command_hex_capture", captures[0]
        elif index == cap:
            reason, winner = "turn_limit", ""
        else:
            continue
        status = "turn_limit" if reason == "turn_limit" else "terminal"
        if (index != len(history) or game.get("final_alive_counts") != counts
                or (game["status"], game["termination_reason"], game["winner_group"]) != (status, reason, winner)):
            raise ValueError("termination disagrees with replay")
        return
    raise ValueError("premature termination")


def _pair(seed, repeat, manifest, traces, observed, benchmark, starts):
    if (manifest["code_revision"] != observed["rules_version"]
            or manifest["rules_version"] != observed["rules_version"]
            or any(manifest.get(k) != v for k, v in benchmark.items())):
        raise ValueError("unexpected benchmark or revision")
    arena.verified_games(observed["plan"], manifest, traces, [(seed, side) for side in gate.FACTIONS])
    for role in arena.ROLES:
        settings = manifest[role + "_settings"]
        if settings["evaluator_settings"] != {} or set(settings) != arena.FLAGS | {
            "evaluator", "policy", "own_max_actions_per_unit", "opponent_max_actions_per_unit",
            "own_max_plans", "opponent_max_plans", "exploration_profile", "exploration_seed",
            "fixed_other_group_actions", "evaluator_settings",
        }:
            raise ValueError("unexpected search settings")
    digest = gate.conditions_digest({"frozen_conditions": observed})
    pair = manifest["games"][0]["pair_id"]
    rows = []
    for game, trace in zip(manifest["games"], traces):
        side = game["challenger_group"]
        if (not pair.endswith(f"-s{seed}") or pair != game["pair_id"] or pair != trace["pair_id"]
                or game["game_id"] != f"{pair}-challenger-{side}"):
            raise ValueError("unexpected opening")
        state = trace["history"][0].get("state_before")
        scenario = game.get("base_scenario_id")
        if not isinstance(state, dict) or not state or not isinstance(scenario, str) or not scenario.strip():
            raise ValueError("missing opening evidence")
        start = hashlib.sha256(json.dumps(state, sort_keys=True, allow_nan=False).encode()).hexdigest()
        opening = (scenario, game.get("max_turns"), start)
        if (game.get("start_sha256") != start or type(game.get("max_turns")) is not int
                or any(k in trace and trace[k] != game[k] for k in ("base_scenario_id", "max_turns", "start_sha256"))
                or starts.setdefault(seed, opening) != opening):
            raise ValueError("inconsistent opening evidence")
        _verify_termination(game, trace["history"])
        if game["status"] == "turn_limit":
            agent, outcome = "unresolved", "turn_cap"
        else:
            agent, outcome = {side: ("challenger", "win"), game["champion_group"]: ("champion", "loss"),
                              "": ("draw", "draw")}[game["winner_group"]]
        if agent != game["winner_agent"]:
            raise ValueError("inconsistent outcome")
        times = [turn[f] for turn in trace["decision_times_ms"] for f in gate.FACTIONS]
        if any(type(t) not in (int, float) or not math.isfinite(t) or t < 0 for t in times):
            raise ValueError("invalid decision timing")
        rows.append(dict(seed=seed, repeat=repeat, faction=side, outcome=outcome, game_id=game["game_id"],
                         conditions_sha256=digest, max_decision_ms=max(times)))
    return rows
