"""Bounded local validation runs. No dispatch, training or promotion."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import subprocess

import experiment_records as records

PROJECT = Path(__file__).resolve().parents[1]
ROLES = ("champion", "challenger")
TARGET_MS = 5000
FLAGS = {"distinct_threats", "joint_edits", "selective_depth"}


def now():
    return datetime.now(timezone.utc).isoformat()


def identity(profile):
    return {"kind": "handwritten", "identifier": profile["name"],
            "model_or_checkpoint": "not_applicable",
            "configuration": json.dumps(profile, sort_keys=True)}


def local_conditions(plan, revision, source):
    if not records.COMMIT_SHA_PATTERN.fullmatch(revision):
        raise ValueError("missing code lineage")
    seeds = plan.get("seeds")
    if not seeds or any(type(seed) is not int or not 0 < seed < 2**31 for seed in seeds) or len(set(seeds)) != len(seeds):
        raise ValueError("declare distinct opening seeds")
    if type(plan.get("incremental_usd")) is not int or plan["incremental_usd"] != 0:
        raise ValueError("only known zero incremental cost is allowed")
    for key, required in (("game_cap", 2 * len(seeds)), ("seconds_cap", 1)):
        if type(plan.get(key)) is not int or plan[key] < required:
            raise ValueError(f"insufficient {key}")
    for role in ROLES:
        profile = plan[role]
        if role == "champion" and set(profile) == {"name", "specialist"}:
            if profile["specialist"] not in ("predictive", "rush", "retreat"):
                raise ValueError("unknown screening opponent")
            continue
        if set(profile) - {"name", "own", "replies", "flags"}:
            raise ValueError("unknown profile option")
        for key in ("own", "replies"):
            if type(profile.get(key)) is not int or not 1 <= profile[key] <= 8:
                raise ValueError("expected bounded plan counts")
        flags = profile.get("flags", {})
        if not isinstance(flags, dict) or set(flags) - FLAGS:
            raise ValueError("unsupported search flags")
        if any(type(flag) is not bool for flag in flags.values()):
            raise ValueError("expected boolean search flags")
    if plan["champion"]["name"] == plan["challenger"]["name"]:
        raise ValueError("distinct policy names required")
    return {
        "code_revision": "git:" + revision, "rules_version": revision,
        "fixture_or_seed_source": source, "plan": plan,
        "challenger": identity(plan["challenger"]),
        "handwritten_evaluator": identity(plan["champion"]),
        "execution": {"runner_type": "local CPU", "worker_count": 1,
                      "hardware": platform.platform(), "decision_time_budget_ms": TARGET_MS,
                      "timing": "observed target only, fixed work"},
    }


def freeze(plan, revision):
    started = now()
    source = "compact-v4-" + "-".join(map(str, plan.get("seeds") or []))
    record = {
        "record_schema_version": 1, "experiment_id": plan["experiment_id"],
        "status": "planned", "created_at": started, "hypothesis": plan["hypothesis"],
        "controlled_change": "Swap named handwritten search settings across both factions.",
        "interpretation": "Pending", "next_decision": "Inspect validation evidence.",
        "authorship": dict.fromkeys(["hypothesis", "interpretation", "next_decision"], "agent"),
        "frozen_conditions": local_conditions(plan, revision, source),
        "data_sources": [{"source_id": source, "role": "familiar_evaluation"}],
        "pipeline": {"started_at": started, "cycles": [], "training_source_ids": []},
        "raw_evidence": [], "measurements": [], "amendments": [],
        "evidence_quality": "not_yet_measured",
        "promotion_gate": {"gate_version": "validation-only-v1", "state": "not_assessed",
                           "snapshot": {"purpose": "selection"}},
    }
    dataset = {"source_id": source, "pool": "validation", "seeds": plan["seeds"]}
    known = json.loads(Path(records.__file__).with_name("known_datasets.json").read_text())
    additions = [] if dataset in known["datasets"] else [dataset]
    records.check_pools(record, {"datasets": additions}, "selection")
    return record


def verified_metrics(record, manifest, traces):
    frozen = record["frozen_conditions"]
    plan = frozen["plan"]
    revision = frozen["code_revision"].split(":")[1]
    if (record["experiment_id"] != plan["experiment_id"]
            or frozen["rules_version"] != revision
            or frozen["challenger"] != identity(plan["challenger"])
            or frozen["handwritten_evaluator"] != identity(plan["champion"])):
        raise ValueError("frozen identity mismatch")
    expected = [(seed, side) for seed in plan["seeds"] for side in ("terran", "zerg")]
    return verified_run(plan, manifest, traces, revision, revision, expected)


def verified_run(plan, manifest, traces, revision, rules, expected):
    if (manifest["code_revision"] != revision or manifest["rules_version"] != rules
            or manifest["arena_suite_version"] != 4 or manifest["map_profile"] != "compact_v1"):
        raise ValueError("arena lineage mismatch")
    return verified_games(plan, manifest, traces, expected)


def verified_games(plan, manifest, traces, expected):
    """Check mirrored results after the caller verifies its own suite and revision."""
    games = manifest["games"]
    if len(traces) != len(games) or [(g["scenario_seed"], g["challenger_group"]) for g in games] != expected:
        raise ValueError("missing mirrored games or traces")
    outcomes = Counter(game["winner_agent"] for game in games)
    if set(outcomes) - {*ROLES, "draw", "unresolved"} or outcomes != Counter({
            k: v for k, v in manifest["counts"].items() if v}):
        raise ValueError("outcomes do not match the completed games")
    if Counter(game["termination_reason"] for game in games) != manifest["termination_counts"]:
        raise ValueError("termination totals do not match games")
    metrics = {"counts": manifest["counts"], "incremental_usd": 0, "usd_per_game": 0}
    for role in ROLES:
        profile = plan[role]
        settings = manifest[role + "_settings"]
        if "specialist" in profile:
            if settings != {"specialist": profile["specialist"]} or manifest[role + "_profile"] != profile["name"]:
                raise ValueError("screening opponent mismatch")
            required = settings
        else:
            required = dict(evaluator="handwritten", policy="opponent_response",
                        own_max_actions_per_unit=8, opponent_max_actions_per_unit=8,
                        exploration_profile="greedy", exploration_seed=0,
                        fixed_other_group_actions={}, own_max_plans=profile["own"],
                        opponent_max_plans=profile["replies"], **profile.get("flags", {}))
        # Earlier runs predate the flags. Missing flags were disabled.
        for flag in FLAGS:
            if settings.get(flag, False) != profile.get("flags", {}).get(flag, False):
                raise ValueError("policy flag mismatch")
        if manifest[role + "_profile"] != profile["name"] or any(settings.get(k) != v for k, v in required.items()):
            raise ValueError("policy configuration mismatch")
        times = []
        simulations = 0
        for game, trace in zip(games, traces):
            history = trace["history"]
            if (not game["valid"] or game["game_id"] != trace["game_id"]
                    or game["winner_agent"] != trace["winner_agent"]
                    or not history or len(history) != game["turns_played"]
                    or {game["champion_group"], game["challenger_group"]} != {"terran", "zerg"}):
                raise ValueError("invalid game or replay")
            side = game[role + "_group"]
            if len(trace["decision_times_ms"]) != len(history):
                raise ValueError("missing decision timings")
            search = game[role + "_search"]
            if (search["decisions"] != len(history)
                    or search["simulations"] != sum(t[side + "_search_simulations"] for t in history)):
                raise ValueError("game search totals do not match traces")
            for turn, timing in zip(history, trace["decision_times_ms"]):
                if not isinstance(turn.get(side + "_actions"), list):
                    raise ValueError("missing joint orders")
                times.append(timing[side])
                simulations += turn[side + "_search_simulations"]
        if simulations != manifest[role + "_search_simulations"]:
            raise ValueError("simulation totals do not match traces")
        times.sort()
        metrics[role] = dict(identifier=profile["name"], decisions=len(times), simulations=simulations,
                             p50_ms=times[(len(times)-1)//2], p95_ms=times[(95*len(times)-1)//100],
                             target_misses=sum(ms > TARGET_MS for ms in times))
    return metrics


def complete(record, manifest, traces):
    metrics = verified_metrics(record, manifest, traces)
    games = manifest["games"]
    ended = now()
    started = record["created_at"]
    elapsed = (datetime.fromisoformat(ended) - datetime.fromisoformat(started)).total_seconds()
    cycle = dict(cycle_id="local", started_at=started, ended_at=ended, elapsed_seconds=elapsed,
                 data_volume={"games": len(games)}, diagnostics=metrics, interim_result="Validation only")
    record["pipeline"].update(ended_at=ended, total_experiment_elapsed_seconds=elapsed,
                              candidate_pipeline_elapsed_seconds=0, final_evaluation_elapsed_seconds=elapsed,
                              cycles=[cycle])
    reason = "Validation openings cannot confirm promotion."
    record["promotion_gate"].update(state="diagnostic_only", eligibility_assessment={
        "eligible": False, "blocking_reasons": [reason],
        "checks": [dict(check_id="purpose", passed=False, detail=reason)],
        "outcome_checks": [dict(check_id="matched", passed=True, detail="Both seats completed.")],
    })
    record["raw_evidence"] = [
        dict(reference=f"{record['experiment_id']}/{file}", description=description)
        for file, description in (("manifest.json", "Per-game outcomes and settings"),
                                  ("traces.jsonl", "Joint orders and per-turn search metrics"))
    ]
    delta = metrics["challenger"]["simulations"] - metrics["champion"]["simulations"]
    record.update(status="completed", evidence_quality="reproducible_raw_output",
                  measurements=[dict(measurement_id="validation", recorded_at=ended, raw_metrics=metrics)],
                  interpretation=f"Challenger used {delta:+d} simulations relative to champion. Match strength remains inconclusive.",
                  next_decision="Review paired outcomes and timing before selecting another comparison. Keep defaults.")
    return record


def clean_revision():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=PROJECT, text=True).strip()

    if git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("commit tracked changes before measurement")
    # Include ignored runtime inputs too. Godot cache and generated sidecars are local.
    if git("ls-files", "--others", "--", ".", ":!*.uid", ":!.godot", ":!*.pyc"):
        raise ValueError("remove or commit untracked project inputs before measurement")
    return git("rev-parse", "HEAD")


def run(plan, root, godot):
    revision = clean_revision()
    record = freeze(plan, revision)
    experiment = record["experiment_id"]
    out = root / experiment
    out.mkdir(parents=True)
    path = out / "plan.json"
    path.write_text(json.dumps(plan))
    records.start_experiment(root, record)
    try:
        record["status"] = "in_progress"
        records.write_record(root, record)
        command = [godot, "--headless", "--log-file", str(out / "godot.log"),
                   "--path", str(PROJECT), "res://tools/ai_arena.tscn", "--",
                   f"--local-plan={path}", f"--out={out}", f"--code-revision={revision}",
                   f"--rules-version={revision}"]
        subprocess.run(command, timeout=plan["seconds_cap"], check=True)
        if "SCRIPT ERROR" in (out / "godot.log").read_text():
            raise ValueError("Godot script errors during measurement")
        manifest = json.loads((out / "manifest.json").read_text())
        traces = [json.loads(line) for line in (out / "traces.jsonl").read_text().splitlines()]
        records.write_record(root, complete(record, manifest, traces))
    except Exception as exc:
        records.invalidate_experiment(root, experiment, str(exc))
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--godot", default="godot")
    args = parser.parse_args()
    run(json.loads(args.plan.read_text()), args.output.resolve(), args.godot)
