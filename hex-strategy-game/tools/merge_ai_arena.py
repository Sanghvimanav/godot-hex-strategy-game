#!/usr/bin/env python3
"""Merge deterministic AI arena shards and write a compact tournament summary."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

PASSIVE_ACTION_KEYS = {"reload", "rest", "rest_no_energy"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-root", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument(
        "--checkpoint-source",
        default="",
        help="Reproducible checkpoint provenance such as artifact:123 or run:456/file.pt",
    )
    parser.add_argument(
        "--experiment-record-root",
        default="",
        help="Experiment-record root to update after the merged manifest is written",
    )
    parser.add_argument("--experiment-id", default="")
    parser.add_argument("--recorded-at", default="")
    parser.add_argument("--arena-started-at", default="")
    parser.add_argument("--pipeline-ended-at", default="")
    parser.add_argument("--candidate-pipeline-elapsed-seconds", type=float)
    parser.add_argument("--final-evaluation-elapsed-seconds", type=float)
    parser.add_argument("--total-experiment-elapsed-seconds", type=float)
    parser.add_argument("--raw-artifact-reference", default="")
    parser.add_argument(
        "--complete-experiment",
        action="store_true",
        help="derive elapsed times from the Experiment record and close it after the Arena merge",
    )
    parser.add_argument("--runner-type", default="")
    parser.add_argument("--hardware", default="")
    parser.add_argument("--worker-count", type=int)
    parser.add_argument("--champion-decision-time-budget-ms", type=float)
    parser.add_argument("--challenger-decision-time-budget-ms", type=float)
    parser.add_argument("--unit-time-limit-ms", type=float)
    return parser.parse_args()


def _validate_experiment_record_args(args: argparse.Namespace) -> None:
    context_values = (
        args.experiment_id,
        args.recorded_at,
        args.arena_started_at,
        args.pipeline_ended_at,
        args.raw_artifact_reference,
    )
    elapsed_values = (
        args.candidate_pipeline_elapsed_seconds,
        args.final_evaluation_elapsed_seconds,
        args.total_experiment_elapsed_seconds,
    )
    if not args.experiment_record_root and (
        args.complete_experiment or any(value not in ("", None) for value in (*context_values, *elapsed_values))
    ):
        raise SystemExit("--experiment-record-root is required for Experiment record reporting")
    if not args.experiment_record_root:
        return
    if any(value in ("", None) for value in context_values):
        raise SystemExit("all Experiment record context arguments are required together")
    if args.complete_experiment:
        if any(value is not None for value in elapsed_values):
            raise SystemExit("--complete-experiment derives elapsed times; do not provide elapsed-time arguments")
    elif any(value is None for value in elapsed_values):
        raise SystemExit("all Experiment record elapsed-time arguments are required together")


def _execution_provenance(args: argparse.Namespace) -> dict | None:
    values = (
        args.runner_type,
        args.hardware,
        args.worker_count,
        args.champion_decision_time_budget_ms,
        args.challenger_decision_time_budget_ms,
        args.unit_time_limit_ms,
    )
    if all(value in ("", None) for value in values):
        return None
    if any(value in ("", None) for value in values):
        raise SystemExit("all Arena execution provenance arguments are required together")
    if args.worker_count < 1:
        raise SystemExit("--worker-count must be positive")
    if any(value <= 0 for value in values[3:]):
        raise SystemExit("Arena decision-time and unit-time limits must be positive")
    return {
        "runner_type": args.runner_type,
        "hardware": args.hardware,
        "worker_count": args.worker_count,
        "champion_decision_time_budget_ms": args.champion_decision_time_budget_ms,
        "challenger_decision_time_budget_ms": args.challenger_decision_time_budget_ms,
        "unit_time_limit_ms": args.unit_time_limit_ms,
    }


def _new_action_counter() -> dict:
    return {"actions": 0, "passive_actions": 0, "action_keys": Counter()}


def _record_actions(counter: dict, actions: list) -> None:
    for action in actions:
        if not isinstance(action, dict):
            continue
        key = str(action.get("action_key", action.get("type", "unknown")))
        counter["actions"] += 1
        counter["action_keys"][key] += 1
        if key in PASSIVE_ACTION_KEYS:
            counter["passive_actions"] += 1


def _freeze_action_counter(counter: dict) -> dict:
    actions = int(counter["actions"])
    passive = int(counter["passive_actions"])
    return {
        "actions": actions,
        "passive_actions": passive,
        "passive_rate": passive / actions if actions else 0.0,
        "action_keys": dict(counter["action_keys"]),
    }


def main() -> int:
    args = parse_args()
    _validate_experiment_record_args(args)
    execution_provenance = _execution_provenance(args)
    root = Path(args.input_root)
    manifests = sorted(root.glob("**/manifest.json"))
    if not manifests:
        raise SystemExit(f"No arena manifests found under {root}")

    shards = [json.loads(path.read_text()) for path in manifests]
    first = shards[0]
    invariant_keys = [
        "manifest_schema_version",
        "arena_suite_version",
        "preset",
        "seed_base",
        "rules_version",
        "code_revision",
        "map_profile",
        "champion_profile",
        "challenger_profile",
        "champion_evaluator",
        "challenger_evaluator",
        "preset_games",
        "preset_pairs",
        "shard_count",
    ]
    for shard in shards[1:]:
        for key in invariant_keys:
            if shard.get(key) != first.get(key):
                raise SystemExit(
                    f"Arena shard metadata mismatch for {key}: "
                    f"{shard.get(key)!r} != {first.get(key)!r}"
                )

    expected_shards = int(first["shard_count"])
    shard_indexes = sorted(int(shard["shard_index"]) for shard in shards)
    if shard_indexes != list(range(expected_shards)):
        raise SystemExit(
            f"Arena shards incomplete: got {shard_indexes}, "
            f"expected 0..{expected_shards - 1}"
        )

    games = []
    seen_game_ids = set()
    for shard in shards:
        for game in shard.get("games", []):
            game_id = game.get("game_id", "")
            if not game_id or game_id in seen_game_ids:
                raise SystemExit(f"Missing or duplicate arena game_id: {game_id!r}")
            seen_game_ids.add(game_id)
            games.append(game)
    games.sort(key=lambda row: row["game_id"])
    game_by_id = {game["game_id"]: game for game in games}

    expected_games = int(first["preset_games"])
    if len(games) != expected_games:
        raise SystemExit(
            f"Arena game coverage mismatch: got {len(games)}, expected {expected_games}"
        )

    pairs = defaultdict(list)
    for game in games:
        pairs[game["pair_id"]].append(game)
    expected_pairs = int(first["preset_pairs"])
    if len(pairs) != expected_pairs:
        raise SystemExit(
            f"Arena pair coverage mismatch: got {len(pairs)}, expected {expected_pairs}"
        )
    for pair_id, rows in pairs.items():
        groups = sorted(row["challenger_group"] for row in rows)
        if len(rows) != 2 or groups != ["terran", "zerg"]:
            raise SystemExit(f"Arena pair {pair_id} is not a complete side swap: {groups}")

    counts = Counter(game["winner_agent"] for game in games)
    termination_counts = Counter(game["termination_reason"] for game in games)
    decisive = counts["challenger"] + counts["champion"]
    decisive_win_rate = counts["challenger"] / decisive if decisive else 0.0

    family_counts: dict[str, Counter] = defaultdict(Counter)
    challenger_faction_counts: dict[str, Counter] = defaultdict(Counter)
    winner_faction_counts = Counter()
    for game in games:
        outcome = str(game.get("winner_agent", "failed"))
        family = str(game.get("base_scenario_id", "unknown"))
        challenger_group = str(game.get("challenger_group", "unknown"))
        family_counts[family][outcome] += 1
        challenger_faction_counts[challenger_group][outcome] += 1
        if outcome in {"challenger", "champion"}:
            winner_group = str(game.get("winner_group", "unknown"))
            winner_faction_counts[winner_group] += 1
        else:
            winner_faction_counts[outcome] += 1

    pair_counts = Counter()
    scored_pairs = 0
    pair_family_counts: dict[str, Counter] = defaultdict(Counter)
    for rows in pairs.values():
        points = 0.0
        scored = 0
        family = str(rows[0].get("base_scenario_id", "unknown"))
        for game in rows:
            outcome = game["winner_agent"]
            if outcome == "challenger":
                points += 1.0
                scored += 1
            elif outcome == "champion":
                scored += 1
            elif outcome == "draw":
                points += 0.5
                scored += 1
        if scored != 2:
            pair_counts["unresolved"] += 1
            pair_family_counts[family]["unresolved"] += 1
            continue
        scored_pairs += 1
        if points > 1.0:
            pair_counts["challenger"] += 1
            pair_family_counts[family]["challenger"] += 1
        elif points < 1.0:
            pair_counts["champion"] += 1
            pair_family_counts[family]["champion"] += 1
        else:
            pair_counts["tie"] += 1
            pair_family_counts[family]["tie"] += 1

    # Decision-level action diagnostics use submitted actions, not execution
    # summaries, so simultaneous conflicts/cancellations do not distort what the
    # evaluator actually chose.
    traces = []
    for trace_path in sorted(root.glob("**/traces.jsonl")):
        for raw in trace_path.read_text().splitlines():
            if raw.strip():
                traces.append(json.loads(raw))
    trace_ids = {str(trace.get("game_id", "")) for trace in traces}
    if trace_ids != set(game_by_id):
        missing = sorted(set(game_by_id) - trace_ids)
        extra = sorted(trace_ids - set(game_by_id))
        raise SystemExit(f"Arena trace coverage mismatch: missing={missing}, extra={extra}")

    overall_action_counts = {
        "challenger": _new_action_counter(),
        "champion": _new_action_counter(),
    }
    family_action_counts = defaultdict(
        lambda: {"challenger": _new_action_counter(), "champion": _new_action_counter()}
    )
    faction_action_counts = defaultdict(
        lambda: {"challenger": _new_action_counter(), "champion": _new_action_counter()}
    )
    for trace in traces:
        game_id = str(trace.get("game_id", ""))
        game = game_by_id[game_id]
        family = str(game.get("base_scenario_id", "unknown"))
        agent_groups = {
            "challenger": str(game.get("challenger_group", "")),
            "champion": str(game.get("champion_group", "")),
        }
        for turn in trace.get("history", []):
            if not isinstance(turn, dict):
                continue
            for agent, group in agent_groups.items():
                actions = turn.get(f"{group}_actions", [])
                if not isinstance(actions, list):
                    continue
                _record_actions(overall_action_counts[agent], actions)
                _record_actions(family_action_counts[family][agent], actions)
                _record_actions(faction_action_counts[group][agent], actions)

    passivity = {
        "passive_action_keys": sorted(PASSIVE_ACTION_KEYS),
        "challenger": _freeze_action_counter(overall_action_counts["challenger"]),
        "champion": _freeze_action_counter(overall_action_counts["champion"]),
        "by_family": {
            family: {
                agent: _freeze_action_counter(counters[agent])
                for agent in ("challenger", "champion")
            }
            for family, counters in sorted(family_action_counts.items())
        },
        "by_faction": {
            faction: {
                agent: _freeze_action_counter(counters[agent])
                for agent in ("challenger", "champion")
            }
            for faction, counters in sorted(faction_action_counts.items())
        },
    }

    def search_totals(agent_key: str) -> dict:
        elapsed = 0.0
        decisions = 0
        simulations = 0
        max_elapsed = 0.0
        for game in games:
            metrics = game.get(f"{agent_key}_search", {})
            elapsed += float(metrics.get("elapsed_ms", 0.0))
            decisions += int(metrics.get("decisions", 0))
            simulations += int(metrics.get("simulations", 0))
            max_elapsed = max(max_elapsed, float(metrics.get("max_elapsed_ms", 0.0)))
        return {
            "decisions": decisions,
            "elapsed_ms": elapsed,
            "mean_decision_ms": elapsed / decisions if decisions else 0.0,
            "max_decision_ms": max_elapsed,
            "simulations": simulations,
            "simulations_per_decision": simulations / decisions if decisions else 0.0,
        }

    champion_search = search_totals("champion")
    challenger_search = search_totals("challenger")
    max_non_progress = max(
        (int(game.get("max_non_progress_streak", 0)) for game in games), default=0
    )
    mean_turns = sum(int(game.get("turns_played", 0)) for game in games) / len(games)

    merged = {
        "manifest_schema_version": first["manifest_schema_version"],
        "arena_suite_version": first["arena_suite_version"],
        "preset": first["preset"],
        "seed_base": first["seed_base"],
        "rules_version": first["rules_version"],
        "code_revision": first["code_revision"],
        "map_profile": first.get("map_profile", "legacy_v1"),
        "checkpoint_source": args.checkpoint_source,
        "champion_profile": first["champion_profile"],
        "challenger_profile": first["challenger_profile"],
        "champion_evaluator": first["champion_evaluator"],
        "challenger_evaluator": first["challenger_evaluator"],
        "champion_settings": first["champion_settings"],
        "challenger_settings": first["challenger_settings"],
        "generation_shards": expected_shards,
        "games": games,
        "games_played": len(games),
        "pairs_played": len(pairs),
        "counts": dict(counts),
        "pair_counts": dict(pair_counts),
        "family_counts": {key: dict(value) for key, value in family_counts.items()},
        "pair_family_counts": {
            key: dict(value) for key, value in pair_family_counts.items()
        },
        "challenger_faction_counts": {
            key: dict(value) for key, value in challenger_faction_counts.items()
        },
        "winner_faction_counts": dict(winner_faction_counts),
        "passivity": passivity,
        "scored_pairs": scored_pairs,
        "termination_counts": dict(termination_counts),
        "decisive_games": decisive,
        "challenger_decisive_win_rate": decisive_win_rate,
        "mean_turns": mean_turns,
        "max_non_progress_streak": max_non_progress,
        "champion_search": champion_search,
        "challenger_search": challenger_search,
    }
    if execution_provenance is not None:
        merged["execution_provenance"] = execution_provenance

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "manifest.json").write_text(json.dumps(merged, indent=2) + "\n")
    if args.experiment_record_root:
        from experiment_records import complete_arena, compile_merged_arena

        if args.complete_experiment:
            complete_arena(
                Path(args.experiment_record_root),
                args.experiment_id,
                merged,
                args.recorded_at,
                args.arena_started_at,
                args.pipeline_ended_at,
                args.raw_artifact_reference,
            )
        else:
            compile_merged_arena(
                Path(args.experiment_record_root),
                args.experiment_id,
                merged,
                args.recorded_at,
                args.arena_started_at,
                args.pipeline_ended_at,
                args.candidate_pipeline_elapsed_seconds,
                args.final_evaluation_elapsed_seconds,
                args.total_experiment_elapsed_seconds,
                args.raw_artifact_reference,
            )

    unresolved_games = [
        game["game_id"] for game in games if game["winner_agent"] == "unresolved"
    ]

    family_lines = [
        "| Family | Neural wins | Handwritten wins | Draws | Unresolved | Pair: neural | Pair: handwritten | Pair ties |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for family in sorted(family_counts):
        game_row = family_counts[family]
        pair_row = pair_family_counts[family]
        family_lines.append(
            f"| {family} | {game_row['challenger']} | {game_row['champion']} | "
            f"{game_row['draw']} | {game_row['unresolved']} | {pair_row['challenger']} | "
            f"{pair_row['champion']} | {pair_row['tie']} |"
        )

    faction_lines = [
        "| Neural playing as | Neural wins | Handwritten wins | Draws | Unresolved |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for faction in ["terran", "zerg"]:
        row = challenger_faction_counts[faction]
        faction_lines.append(
            f"| {faction} | {row['challenger']} | {row['champion']} | "
            f"{row['draw']} | {row['unresolved']} |"
        )

    passivity_lines = [
        "| Agent | Passive actions | Unit actions | Passive rate |",
        "| --- | ---: | ---: | ---: |",
    ]
    for agent in ("challenger", "champion"):
        row = passivity[agent]
        passivity_lines.append(
            f"| {agent.capitalize()} | {row['passive_actions']} | {row['actions']} | {row['passive_rate']:.1%} |"
        )

    passivity_family_lines = [
        "| Family | Challenger passive | Champion passive |",
        "| --- | ---: | ---: |",
    ]
    for family in sorted(passivity["by_family"]):
        row = passivity["by_family"][family]
        challenger_row = row["challenger"]
        champion_row = row["champion"]
        passivity_family_lines.append(
            f"| {family} | {challenger_row['passive_actions']}/{challenger_row['actions']} "
            f"({challenger_row['passive_rate']:.1%}) | "
            f"{champion_row['passive_actions']}/{champion_row['actions']} "
            f"({champion_row['passive_rate']:.1%}) |"
        )

    checkpoint_line = args.checkpoint_source or "not recorded"
    summary = f"""## Seeded AI arena

| Metric | Result |
| --- | ---: |
| Preset | {first['preset']} |
| Map profile | {first.get('map_profile', 'legacy_v1')} |
| Generated pairs | {len(pairs)} |
| Games | {len(games)} |
| Challenger wins | {counts['challenger']} |
| Champion wins | {counts['champion']} |
| Draws | {counts['draw']} |
| Unresolved turn limits | {counts['unresolved']} |
| Challenger decisive win rate | {decisive_win_rate:.1%} |
| Challenger pair wins | {pair_counts['challenger']} |
| Champion pair wins | {pair_counts['champion']} |
| Tied pairs | {pair_counts['tie']} |
| Unresolved pairs | {pair_counts['unresolved']} |
| Mean turns | {mean_turns:.2f} |
| Max non-progress streak | {max_non_progress} |
| Challenger mean decision time | {challenger_search['mean_decision_ms']:.1f} ms |
| Champion mean decision time | {champion_search['mean_decision_ms']:.1f} ms |
| Challenger sims / decision | {challenger_search['simulations_per_decision']:.1f} |
| Champion sims / decision | {champion_search['simulations_per_decision']:.1f} |

**Champion:** `{first['champion_profile']}` / `{first['champion_evaluator']}`  
**Challenger:** `{first['challenger_profile']}` / `{first['challenger_evaluator']}`  
**Checkpoint source:** `{checkpoint_line}`  
**Winning factions:** `{dict(winner_faction_counts)}`  
**Termination reasons:** `{dict(termination_counts)}`  
**Unresolved games:** {', '.join(unresolved_games) or 'none'}

### Results by scenario family

{chr(10).join(family_lines)}

### Neural results by faction

{chr(10).join(faction_lines)}

### Passivity diagnostics

Passive actions are `{', '.join(sorted(PASSIVE_ACTION_KEYS))}`. Rates use submitted unit actions, before simultaneous resolution.

{chr(10).join(passivity_lines)}

#### Passivity by scenario family

{chr(10).join(passivity_family_lines)}
"""
    (out / "summary.md").write_text(summary)
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
