"""Synthetic one-turn evidence for the supervised CLI. No Godot or simulation."""
import json
from pathlib import Path
import sys


def main(mode, args):
    assert Path.home() == Path.cwd()
    if "--import" in args:
        return
    options = dict(v[2:].split("=", 1) for v in args if "=" in v)
    project = Path(args[args.index("--path") + 1])
    if mode == "build":
        expected_build = int(options["code-revision"] == args[0])
        assert (project / "tools/vanguard_depth.gd").read_text() == str(expected_build)
    out = Path(options["out"])
    if mode == "partial" and "zerg" in out.name:
        return
    plan = json.loads(Path(options["local-plan"]).read_text())
    seed, = plan["seeds"]
    side = options["research-side"]
    other = "terran" if side == "zerg" else "zerg"
    downgrade = mode == "downgrade" and side == "zerg" and seed == 710013
    winner = "champion" if downgrade else "challenger"
    won = other if downgrade else side
    pair = out.name.split("-challenger-")[0]
    game = dict(game_id=out.name, pair_id=pair, scenario_seed=seed, challenger_group=side, champion_group=other,
                base_scenario_id=pair.split("-s")[0], max_turns=(10, 11, 11, 12, 12, 10, 13, 17)[seed % 8],
                map_profile="compact_v1", start_sha256=f"{seed:064x}", final_sha256="e"*64,
                turns_played=1, valid=True, status="terminal", winner_agent=winner, winner_group=won,
                final_alive_counts={"terran": int(won == "terran"), "zerg": int(won == "zerg")},
                termination_reason="elimination", rotation_steps=0, variation_seed=0, variation_passes=0,
                command_hexes={}, hex_radius=4)
    manifest = dict(games=[game], games_requested=1, preset="validation", counts={winner: 1},
                    termination_counts={"elimination": 1}, arena_suite_version=4, map_profile="compact_v1",
                    rules_version=options["rules-version"], code_revision=options["code-revision"])
    for role in ("challenger", "champion"):
        manifest[role+"_profile"] = plan[role]["name"]
        manifest[role+"_settings"] = dict(policy="opponent_response", evaluator="handwritten",
            own_max_actions_per_unit=8, opponent_max_actions_per_unit=8, exploration_profile="greedy",
            exploration_seed=0, fixed_other_group_actions={}, own_max_plans=4, opponent_max_plans=4,
            joint_edits=False, distinct_threats=False, selective_depth=False, **plan[role]["flags"])
        manifest[role+"_search_simulations"] = 1
        game[role+"_search"] = dict(decisions=1, simulations=1)
    depth = dict(total_simulations=0, interrupted_simulations=0, candidates=1, replies=0,
                 selected_rank=0, followups=0, stop="no_contest", completed_rows=[], changed=False)
    audit = dict(control_orders=[], changed=False, shadow_profile="tactical_vanguard_cached", replacements=0,
                 combined=dict(arm="depth", eligible={}, base_actions=[], base_simulations=1, total_simulations=1,
                               depth=depth, deadline_poll=0, elapsed_usec=100))
    turn = dict(terran_actions=[], zerg_actions=[], terran_search_simulations=1, zerg_search_simulations=1,
                retention_audit=audit)
    trace = dict(game_id=out.name, pair_id=pair, winner_agent=winner, termination_reason="elimination",
                 history=[turn], decision_times_ms=[dict(terran=1, zerg=1)])
    track = plan["challenger"]["name"].removeprefix("tactical_vanguard_")
    if track in ("scoring", "both"):
        audit["combined"].update(arm=track, eligible=dict(preserve_race=False, race_shot=False))
        if track == "scoring":
            audit["combined"]["depth"] = {}
    if track == "cached":
        turn["retention_audit"] = dict(control_orders=[], changed=False, shadow_profile="tactical_vanguard",
                                       replacements=0, formation_reuses=0, cover_reuses=0)
        if mode == "no-time":
            trace["decision_times_ms"][0][side] = 0
        if mode == "extra-work":
            turn[other + "_search_simulations"] = 17
            manifest["champion_search_simulations"] = game["champion_search"]["simulations"] = 17
    (out / "manifest.json").write_text(json.dumps(manifest))
    (out / "traces.jsonl").write_text(json.dumps(trace))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
