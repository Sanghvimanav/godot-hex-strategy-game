"""One bounded local Sentinel validation. Inspection and analysis never play games."""
import argparse
import signal
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
import time
import math
from collections import Counter, defaultdict
from itertools import product
import re

import experiment_records as records
from research_resources import Admission, Request
import handwritten_arena
from research_execution import FAMILIES, CAPS, SIDES, encode, local_conditions

EXPERIMENT = "exp-sentinel-screen-158"
SEEDS = tuple(range(873000, 873008))
ARMS = ("balanced", "vanguard_sentinel")
OPPONENTS = ("predictive", "rush", "retreat", "balanced")
REVISION = "e3090005f6d838e31d9dbb7f00b474f67f7323a9"


def roster():
    # Independent snapshot of the #154 freeze. Resolve actual settings in Godot.
    common = dict(selective_depth=False, joint_edits=False, distinct_threats=False,
                  policy="opponent_response", evaluator="handwritten", evaluator_settings={},
                  own_max_actions_per_unit=8, own_max_plans=4, opponent_max_actions_per_unit=8,
                  opponent_max_plans=4, fixed_other_group_actions={}, exploration_profile="greedy",
                  exploration_seed=0)
    flags = """forecast_fire secure_entry vary_paths lead_shot spread_out measured_guard
               fast_intercept safe_exit supported_hold cover_fire cache_formation cache_cover_fire
               preserve_race race_shot vanguard_depth defensive_threat coordinated_plans tactical_trade
               stage_support hidden_memory hidden_fire hidden_home confirmed_losses""".split()
    return {side: {profile: dict(
        identity=dict(agent_profile=profile, policy_revision=REVISION, root_simulations=16,
                      deadline_ms=5000, refinement_ms=4500 if profile == ARMS[1] else 0),
        settings={**common, **(dict.fromkeys(flags, True) if profile == ARMS[1] else {})})
        for profile in ARMS} for side in SIDES}


def freeze(revision, snapshot, starts, registry):
    if encode(snapshot) != encode(roster()):
        raise ValueError("effective roster changed")
    if (set(starts) != set(map(str, SEEDS)) or len(set(starts.values())) != len(SEEDS)
            or any(not re.fullmatch("[0-9a-f]{64}", h) for h in starts.values())):
        raise ValueError("expected eight independent validation openings")
    plan = dict(experiment_id=EXPERIMENT,
                hypothesis="Sentinel improves on Balanced on unfamiliar maps without specialist regressions.",
                seeds=list(SEEDS), seconds_cap=3600, incremental_usd=0, game_cap=128,
                champion=dict(name=ARMS[0], own=4, replies=4),
                challenger=dict(name=ARMS[1], own=4, replies=4))
    record = handwritten_arena.freeze(plan, revision)
    plan.update(roster_version=1, roster=snapshot, openings=starts, opponents=list(OPPONENTS),
                suite=4, map_profile="compact_v1", preset="fast", allow_retry=False)
    conditions = record["frozen_conditions"]
    conditions["execution"]["timing"] = "Arena complete decisions, reject beyond 5000 ms"
    for role, arm in zip(("handwritten_evaluator", "challenger"), ARMS):
        conditions[role]["configuration"] = json.dumps(snapshot["terran"][arm], sort_keys=True)
    record["data_sources"][0]["role"] = "unfamiliar_evaluation"
    dataset = dict(source_id=conditions["fixture_or_seed_source"], pool="validation", seeds=list(SEEDS))
    records.check_pools(record, {**registry, "datasets": [*registry["datasets"], dataset]}, "selection")
    return record

def score(rows, arm):
    counts = Counter(r[arm] for r in rows)
    points = counts["win"] + counts["draw"] / 2
    resolved = len(rows) - counts["unresolved"]
    return dict(counts=dict(counts), resolved=resolved, score=points / resolved if resolved else None,
                caps_as_losses=points / len(rows))


def summary(rows):
    a, b = score(rows, "control"), score(rows, "trial")
    delta = b["caps_as_losses"] - a["caps_as_losses"]
    groups = len({r["seed"] for r in rows})
    # Each equally weighted opening difference is bounded by [-1,1].
    width = math.sqrt(2 * math.log(40) / groups)
    resolved_delta = None if None in (a["score"], b["score"]) else b["score"] - a["score"]
    return dict(control=a, trial=b, groups=groups, delta=delta, resolved_delta=resolved_delta,
                interval95=[max(-1, delta - width), min(1, delta + width)],
                changed_orders=sum(r["first_change"] is not None for r in rows))


def timing(decisions):
    times = sorted(d["us"] / 1000 for d in decisions)
    return dict(decisions=len(times), p95_ms=times[math.ceil(.95 * len(times))-1], maximum_ms=max(times),
                root_only=sum(d["stage"] == 1 and d["root"] > 0 for d in decisions),
                cutoffs=sum(d["stop"] == "deadline" for d in decisions),
                **{field: sum(d[field] for d in decisions) for field in ("root", "refinement", "total")})


def validate_game(starts, game):
    seed, opponent, side, arm = game["fixture"]
    limit = CAPS[seed % 8]
    verdict = game["verdict"]
    winner = {"win": side, "loss": "zerg" if side == "terran" else "terran", "draw": "", "unresolved": ""}
    if (game["initial"] != starts[str(seed)] or game["family"] != FAMILIES[seed % 8]
            or game["outcome"] not in ("win", "loss", "draw", "unresolved")
            or verdict["status"] != ("turn_limit" if game["outcome"] == "unresolved" else "terminal")
            or verdict["winner"] != winner[game["outcome"]] or verdict["draw"] is not (game["outcome"] == "draw")
            or not 1 <= len(game["turns"]) <= limit
            or game["outcome"] == "unresolved" and len(game["turns"]) != limit
            or any(game["replay"].get(k) is not True for k in ("original", "board", "legal"))):
        raise ValueError("invalid fixture, outcome or verification")
    for turn in game["turns"]:
        if set(turn) != set(SIDES):
            raise ValueError("missing seat")
        for team, d in turn.items():
            policy = arm if team == side else opponent
            root, extra = d["root"], d["refinement"]
            if (d["profile"] != policy or not isinstance(d["orders"], list)
                    or any(type(d[k]) is not int for k in ("us", "root", "refinement", "total", "completed_rows", "stage", "poll"))
                    or not 0 <= d["completed_rows"] <= extra or d["poll"] < 0
                    or d["stage"] != (2 if d["completed_rows"] else 1)
                    or (d["stop"] == "complete" and not d["completed_rows"])
                    or not isinstance(d["feedback"], list)
                    or (d["poll"] > 0) != (d["stop"] == "deadline")
                    or not 0 < d["us"] <= 5000000 or d["total"] != root + extra
                    or not 0 <= root <= 16 or extra < 0
                    or (policy not in ARMS and root != 0)
                    or (policy == ARMS[1] and d["stop"] not in ("complete", "deadline", "no_contest"))
                    or (policy != ARMS[1] and (extra or d["stop"]))
                    or (d["stop"] == "no_contest" and extra)):
                raise ValueError("invalid policy, work or latency")


def report(starts, games):
    expected = set(product(SEEDS, OPPONENTS, SIDES, ARMS))
    if len(games) != len(expected) or {tuple(g["fixture"]) for g in games} != expected:
        raise ValueError("incomplete or substituted sample")
    return _summarize(starts, games)


def partial(starts, games):
    summary = dict(completed_games=len(games), sealed_dispatch=False, complete_groups=0, status="incomplete")
    complete = []
    for seed in SEEDS:
        group = [g for g in games if g["fixture"][0] == seed]
        expected = set(product([seed], OPPONENTS, SIDES, ARMS))
        if len(group) != len(expected) or {tuple(g["fixture"]) for g in group} != expected:
            break
        complete.extend(group)
        summary["complete_groups"] += 1
    if complete:
        summary.update(_summarize(starts, complete))
    return summary


def _summarize(starts, games):
    pairs, work = defaultdict(dict), defaultdict(list)
    for game in games:
        validate_game(starts, game)
        seed, opponent, side, arm = game["fixture"]
        pairs[seed, opponent, side][arm] = game
        for turn in game["turns"]:
            for team, decision in turn.items():
                work[arm if team == side else "against_" + opponent].append(decision)
    rows = []
    for (seed, opponent, side), pair in pairs.items():
        control, trial = (pair[p] for p in ARMS)
        change = next((i for i, (a, b) in enumerate(zip(control["turns"], trial["turns"]), 1)
                       if a[side]["orders"] != b[side]["orders"]), None)
        rows.append(dict(seed=seed, opponent=opponent, side=side, family=control["family"],
                         control=control["outcome"], trial=trial["outcome"], first_change=change))

    def split(key, names):
        return {k: summary([row for row in rows if row[key] == k]) for k in names if any(row[key] == k for row in rows)}
    result = dict(overall=summary(rows), opponents=split("opponent", OPPONENTS), factions=split("side", SIDES),
                families=split("family", FAMILIES), work={k: timing(v) for k, v in work.items()},
                sealed_dispatch=False, original_verified=len(games), board_verified=len(games),
                new_losses=[r for r in rows if r["trial"] == "loss" and r["control"] != "loss"])
    result["investigate"] = [name for field in ("opponents", "families", "factions")
                             for name, stats in result[field].items()
                             if any(stats[key] is not None and stats[key] < -.05 - 1e-12
                                    for key in ("delta", "resolved_delta"))]
    return result


def prepare(revision, probe, excluded):
    boards = probe["openings"]
    if not excluded or any(type(s) is not int or s in SEEDS for s in excluded):
        raise ValueError("expected disjoint exposed seed inventory")
    starts = {str(s): boards[str(s)] for s in SEEDS}
    if set(starts.values()).intersection(boards[str(s)] for s in excluded):
        raise ValueError("exposed opening under different seed")
    record = freeze(revision, probe["roster"], starts, {"datasets": []})
    record["frozen_conditions"]["plan"]["excluded"] = sorted(set(excluded))
    return record


def admit(record, revision, probe, excluded):
    current = prepare(revision, probe, excluded)
    if (record["status"] != "planned" or record["experiment_id"] != current["experiment_id"]
            or encode(record["frozen_conditions"]) != encode(current["frozen_conditions"])):
        raise ValueError("build, roster or conditions changed since freeze")


def finish(root, record, games, elapsed):
    metrics = report(record["frozen_conditions"]["plan"]["openings"], games)
    seconds = elapsed()
    if not 0 < seconds < 3597:
        raise TimeoutError("screen deadline")
    metrics.update(incremental_usd=0, elapsed_seconds=seconds)
    ended = handwritten_arena.now()
    record["pipeline"].update(ended_at=ended, total_experiment_elapsed_seconds=seconds,
                              candidate_pipeline_elapsed_seconds=0, final_evaluation_elapsed_seconds=seconds,
                              cycles=[dict(cycle_id="local", started_at=record["pipeline"]["started_at"],
                                           ended_at=ended, elapsed_seconds=seconds, data_volume={"games": len(games)},
                                           diagnostics={"groups": len(SEEDS)}, interim_result="Validation only")])
    reason = "Validation openings cannot confirm promotion."
    record["promotion_gate"].update(state="diagnostic_only", eligibility_assessment={
        "eligible": False, "blocking_reasons": [reason],
        "checks": [dict(check_id="purpose", passed=False, detail=reason)],
        "outcome_checks": [dict(check_id="matched", passed=True, detail="Both seats completed.")],
    })
    record.update(status="completed", evidence_quality="reproducible_raw_output",
                  raw_evidence=[dict(reference="games.jsonl", description="Paired orders and decision evidence")],
                  measurements=[dict(measurement_id="validation", recorded_at=ended, raw_metrics=metrics)],
                  interpretation="Matched screen only. Independent review pending.",
                  next_decision="Investigate losses and regressions. No sealed dispatch or promotion.")
    records.write_record(root, record)
    (root / "report.json").write_text(json.dumps(metrics, indent=2))


def capacity(seconds, games, conditions):
    if (not 3600 <= seconds <= 21600 or not 128 <= games <= 10000
            or conditions.on_battery or not conditions.awake or not conditions.storage_safe):
        raise ValueError("insufficient daily headroom, power or storage")


def shared_admission(root):
    common = subprocess.check_output(["git", "rev-parse", "--git-common-dir"],
                                     cwd=handwritten_arena.PROJECT, text=True).strip()
    ledger = handwritten_arena.PROJECT / common / "arena-evidence" / "supervised-local"
    ledger.mkdir(mode=0o700, parents=True, exist_ok=True)
    if ledger.is_symlink() or ledger.parent.is_symlink() or ledger.stat().st_mode & 0o077:
        raise ValueError("expected private shared ledger")
    return Admission(ledger, probe=lambda: local_conditions(root))


@contextmanager
def attempt(admission, root, start):
    state = admission.controller.status()
    if state.get("simulation") or state.get("schedule"):
        raise ValueError("expected supervised local ledger")
    identifier = EXPERIMENT + ":1"
    launches = root / "launches"
    admission.reserve(Request(EXPERIMENT, identifier, 3600, 128, 0))
    failed = True

    def used():
        return launches.stat().st_size if launches.exists() else 0

    def poll():
        reason = admission.poll(identifier, games=used())
        if reason and reason != "attempt_games":
            raise ValueError(reason)

    def timeout(*_):
        raise TimeoutError("screen deadline")

    # Bound blocking prechecks, verification and report construction too.
    previous = signal.signal(signal.SIGALRM, timeout)
    try:
        remaining = start + 3597 - time.monotonic()
        if remaining <= 0:
            timeout()
        signal.setitimer(signal.ITIMER_REAL, remaining)
        yield poll
        failed = False
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        seconds = max(1, math.ceil(time.monotonic() - start))
        admission.finish(identifier, seconds=seconds, games=used(), failed=failed or seconds > 3600,
                         settle_overrun=True)
        if seconds > 3600:
            raise TimeoutError("screen deadline")


def worker(command, deadline, monitor):
    monitor()
    if time.monotonic() >= deadline:
        raise TimeoutError("screen deadline")
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
        try:
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError("screen deadline")
                try:
                    stdout, stderr = proc.communicate(timeout=min(left, 3))
                    break
                except subprocess.TimeoutExpired:
                    monitor()
        except BaseException:
            proc.kill()
            proc.wait()
            raise
        if proc.returncode or "SCRIPT ERROR" in stderr or "Godot Engine v4.6." not in stdout:
            raise ValueError("engine failure: " + stderr[-1000:])
        return stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "run"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--godot", default="godot")
    parser.add_argument("--excluded", required=True, type=Path)
    parser.add_argument("--authorized", action="store_true")
    parser.add_argument("--remaining-games", type=int, default=0)
    parser.add_argument("--remaining-seconds", type=int, default=0)
    args = parser.parse_args()
    if args.action == "run" and not args.authorized:
        parser.error("run requires --authorized after independent review")
    start, started_at = time.monotonic(), handwritten_arena.now()
    root = args.root.resolve()
    if root.is_relative_to(handwritten_arena.PROJECT.parent):
        raise ValueError("use a private output directory outside the checkout")
    if args.action == "freeze":
        root.mkdir(mode=0o700, parents=True)
        execute(args, root, lambda: None, start, started_at)
        return
    if (root / "started").exists() or (root / "launches").exists():
        raise ValueError("already attempted")
    capacity(args.remaining_seconds, args.remaining_games, local_conditions(root))
    with attempt(shared_admission(root), root, start) as poll:
        execute(args, root, poll, start, started_at)


def execute(args, root, monitor, start, started_at):
    revision = handwritten_arena.clean_revision()
    known = json.loads(Path(records.__file__).with_name("known_datasets.json").read_text())
    exposed = {s for dataset in known["datasets"] for s in dataset["seeds"]}
    excluded = sorted(exposed.union(json.loads(args.excluded.read_text())))
    if not set((710013, 710014, 710057, 710068, 710069, 710070)) <= set(excluded):
        raise ValueError("missing exposed Track A openings")

    def engine(command, *values):
        stdout = worker([args.godot, "--headless", "--log-file", str(root / (command + ".log")),
                         "--path", str(handwritten_arena.PROJECT), "res://tools/sentinel_screen.tscn",
                         "--", command, *map(str, values)], start + 3585, monitor)
        if command == "inspect":
            return json.loads(next(line for line in stdout.splitlines() if line.startswith("{")))
        if "Screen complete" not in stdout:
            raise ValueError("incomplete worker")

    probe = engine("inspect", *SEEDS, *excluded)
    planned = root / "plan.json"
    if args.action == "freeze":
        record = prepare(revision, probe, excluded)
        planned.write_bytes(encode(record["frozen_conditions"]["plan"]))
        engine("check", root)
        records.start_experiment(root, record)
        print("Frozen", revision, "at", planned)
        return
    record = json.loads((root / "records/exp-sentinel-screen-158.json").read_text())
    admit(record, revision, probe, excluded)
    plan = record["frozen_conditions"]["plan"]
    if planned.read_bytes() != encode(plan):
        raise ValueError("worker plan changed")
    engine("check", root)
    # Exclusive, persistent claim. No retry of a failed or interrupted attempt.
    (root / "started").touch(exist_ok=False)
    record["pipeline"]["started_at"] = started_at
    record["status"] = "in_progress"
    records.write_record(root, record)
    path = root / "games.jsonl"
    try:
        engine("authorized-run", root)
        monitor()
        if (root / "launches").stat().st_size != 128:
            raise ValueError("incomplete launches")
        if handwritten_arena.clean_revision() != revision:
            raise ValueError("source changed during run")
        games = [json.loads(line) for line in path.read_text().splitlines()]
        monitor()
        finish(root, record, games, lambda: time.monotonic() - start)
    except BaseException as error:
        records.invalidate_experiment(root, record["experiment_id"], f"Screen stopped: {type(error).__name__}")
        complete = []
        if path.exists():
            for line in path.read_text().splitlines():
                try:
                    entry = json.loads(line)
                    validate_game(plan["openings"], entry)
                except (KeyError, TypeError, ValueError):
                    break
                complete.append(entry)
        (root / "incomplete.json").write_text(json.dumps(partial(plan["openings"], complete), indent=2))
        raise


if __name__ == "__main__":
    main()
