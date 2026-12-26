"""Read only explicitly selected, registered Arena v4 validation screens."""
import json
from pathlib import Path

import arena_comparison
import handwritten_arena as arena
from research_execution import FAMILIES, CAPS, ROOT, digest, encode, verify_outcome


def policy(profile):
    if not isinstance(profile["name"], str) or not profile["name"]:
        raise ValueError("missing policy name")
    if "specialist" in profile:
        if set(profile) != {"name", "specialist"} or profile["specialist"] not in ("predictive", "rush", "retreat"):
            raise ValueError("invalid specialist")
    elif (set(profile) - {"name", "own", "replies", "flags"}
          or any(type(profile[k]) is not int or not 1 <= profile[k] <= 8 for k in ("own", "replies"))
          or not isinstance(profile.get("flags", {}), dict)
          or set(profile.get("flags", {})) - arena.FLAGS
          or any(type(v) is not bool for v in profile.get("flags", {}).values())):
        raise ValueError("invalid policy")
    settings = dict(profile)
    settings.pop("name")
    flags = settings.pop("flags", {})
    return dict(settings, flags=sorted(key for key in flags if flags[key]))


def verify_conduct(*rows):
    if any(row.get("illegal_action") or row.get("hidden_information_leak")
           or row.get("legal_play", True) is not True
           or row.get("fair_information", True) is not True for row in rows):
        raise ValueError("Invalid research conduct")


def load_controller(controller, exp):
    if hasattr(controller, "offline_evidence") and (result := controller.offline_evidence(exp)):
        return result
    run = controller.report(exp)
    record, games = run["record"], run["games"]
    if record["experiment_id"] != exp or record["status"] != "completed":
        raise ValueError("Expected completed controller evidence")
    traces = []
    for game in games:
        trace = controller.replay(exp, game["game_id"])
        verify_conduct(record, game, trace, *trace["history"])
        traces.append(trace)
    return run, traces


def verify_settings(plan, manifest):
    for role in arena.ROLES:
        settings = manifest[role + "_settings"]
        known = {"evaluator", "evaluator_settings", "policy", "own_max_actions_per_unit",
                 "opponent_max_actions_per_unit", "own_max_plans", "opponent_max_plans",
                 "exploration_profile", "exploration_seed", "fixed_other_group_actions"} | arena.FLAGS
        if "specialist" not in plan[role] and (set(settings) - known or settings.get("evaluator_settings", {}) != {}):
            raise ValueError("Unrecorded policy settings")


def load_screen(folder: Path):
    name = folder.name
    record_file = folder.parent / "records" / (name + ".json")
    record = json.loads(record_file.read_text())
    frozen = record["frozen_conditions"]
    plan = frozen["plan"]
    source = frozen["fixture_or_seed_source"]
    datasets = json.loads(Path(__file__).with_name("known_datasets.json").read_text())["datasets"]
    if (record["data_sources"] != [dict(source_id=source, role="familiar_evaluation")]
            or dict(source_id=source, pool="validation", seeds=plan["seeds"]) not in datasets
            or not plan.get("record_states") or frozen["execution"]["decision_time_budget_ms"] != arena.TARGET_MS):
        raise ValueError("Expected registered validation screen with recorded states")
    arena.freeze(plan, frozen["rules_version"])
    manifest_file = folder / "manifest.json"
    manifest = json.loads(manifest_file.read_text())
    games = manifest["games"]
    if (manifest["preset"] != "validation"
            or [g["scenario_seed"] for g in games] != [s for s in plan["seeds"] for _ in range(2)]):
        raise ValueError("Unexpected screen openings")

    trace_file = folder / "traces.jsonl"
    if name.startswith("exp-t20-"):
        evidence = ROOT / "docs/ai/t20/evidence" / (name + ".json")
        hashes = json.loads(evidence.read_text())["digests_sha256"]
        for path in (record_file, folder / "plan.json", manifest_file, trace_file):
            if digest(path.read_bytes()) != hashes[str(path.relative_to(folder.parent))]:
                raise ValueError("T20 digest mismatch")

    arena_comparison.compare([folder])
    verify_settings(plan, manifest)
    traces = [json.loads(line) for line in trace_file.read_text().splitlines()]
    for game, trace in zip(games, traces):
        seed = game["scenario_seed"]
        family = FAMILIES[seed % 8]
        pair = f"{family}-s{seed}"
        verify_conduct(record, game, trace, *trace["history"])
        verify_outcome(game, trace, legacy_screen=True)
        if (game["base_scenario_id"] != family or game["max_turns"] != CAPS[seed % 8]
                or game["turns_played"] > game["max_turns"]
                or game["pair_id"] != pair or trace["pair_id"] != pair
                or game["game_id"] != pair + "-challenger-" + game["challenger_group"]):
            raise ValueError("Inconsistent screen game")
        start = trace["history"][0].get("state_before")
        if not isinstance(start, dict) or not start:
            raise ValueError("Missing recorded opening")
        game["start_sha256"] = digest(encode(start))
    for first, second in zip(games[::2], games[1::2]):
        arena_comparison.verify_pair(first, second)
    return record, manifest, traces
