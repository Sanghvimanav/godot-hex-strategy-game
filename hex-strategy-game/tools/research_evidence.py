"""Read only explicitly selected, registered Arena v4 validation screens."""
import json
from pathlib import Path

import arena_comparison
import handwritten_arena as arena
from research_execution import FAMILIES, CAPS, ROOT, digest, encode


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
    for role in arena.ROLES:
        settings = manifest[role + "_settings"]
        known = {"evaluator", "evaluator_settings", "policy", "own_max_actions_per_unit",
                 "opponent_max_actions_per_unit", "own_max_plans", "opponent_max_plans",
                 "exploration_profile", "exploration_seed", "fixed_other_group_actions"} | arena.FLAGS
        if "specialist" not in plan[role] and (set(settings) - known or settings.get("evaluator_settings", {}) != {}):
            raise ValueError("Unrecorded screen policy settings")
    traces = [json.loads(line) for line in trace_file.read_text().splitlines()]
    for game, trace in zip(games, traces):
        seed = game["scenario_seed"]
        family = FAMILIES[seed % 8]
        pair = f"{family}-s{seed}"
        winner = game["winner_agent"]
        reason = game["termination_reason"]
        cap = winner == "unresolved"
        if (game["base_scenario_id"] != family or game["max_turns"] != CAPS[seed % 8]
                or game["turns_played"] > game["max_turns"]
                or game["pair_id"] != pair or trace["pair_id"] != pair
                or game["game_id"] != pair + "-challenger-" + game["challenger_group"]
                or game["winner_group"] != (game[winner + "_group"] if winner in arena.ROLES else "")
                or game["status"] != ("turn_limit" if cap else "terminal")
                or (cap and (reason != "turn_limit" or game["turns_played"] != game["max_turns"]))
                or (not cap and reason not in ("command_hex_capture", "simultaneous_command_hex_capture", "elimination"))
                or (reason == "simultaneous_command_hex_capture" and winner != "draw")
                or (reason == "command_hex_capture" and winner not in arena.ROLES)):
            raise ValueError("Inconsistent screen game")
        game["start_sha256"] = digest(encode(trace["history"][0]["state_before"]))
    for first, second in zip(games[::2], games[1::2]):
        arena_comparison.verify_pair(first, second)
    return record, manifest, traces
