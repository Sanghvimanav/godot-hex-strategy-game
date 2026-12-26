"""Synthetic local Arena v4 bundles exercised through the public controller."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "hex-strategy-game/tools"
sys.path.insert(0, str(TOOLS))
from research_controller import Controller
from ml.tests.test_research_iteration import pair


def sha(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def bundle(plan):
    frozen = plan["record"]["frozen_conditions"]
    seeds = frozen["seeds"]
    registry = dict(datasets=[])
    if frozen["fixture_or_seed_source"].startswith("fresh-"):
        registry["datasets"].append(dict(source_id=frozen["fixture_or_seed_source"],
                                         pool=plan["pool"], seeds=seeds))
    matches = []
    for index, seed in enumerate(seeds):
        for side in ("terran", "zerg"):
            family = ("mixed_force", "hydra_crossfire", "medic_hold", "scout_kite",
                      "worker_screen", "baneling_flank", "attrition", "fester_siege")[seed%8]
            opening = f"{family}-s{seed}"
            win = "iteration" in plan and (len(seeds) <= 32 or index < len(seeds)//8)
            winner = "challenger" if win else "draw"
            group = side if win else ""
            alive = dict(terran=int(group=="terran"), zerg=int(group=="zerg"))
            search = dict(decisions=1, simulations=8)
            game = dict(game_id=opening+"-challenger-"+side, pair_id=opening,
                        base_scenario_id=family, scenario_seed=seed, valid=True,
                        max_turns=(10,11,11,12,12,10,13,17)[seed%8], turns_played=1,
                        variation_seed=1, variation_passes=1, rotation_steps=0, command_hexes={},
                        hex_radius=4, map_profile="compact_v1", start_sha256=sha(seed), final_sha256=sha(alive),
                        challenger_group=side, champion_group="zerg" if side=="terran" else "terran",
                        winner_group=group, winner_agent=winner, status="terminal", final_alive_counts=alive,
                        termination_reason="elimination", challenger_search=search, champion_search=search)
            manifest = dict(code_revision=frozen["code_revision"][4:], rules_version=frozen["rules_version"],
                            preset="validation", games_requested=1, games=[game], counts={winner:1},
                            arena_suite_version=4, map_profile="compact_v1", termination_counts={"elimination":1})
            for role, key in (("champion","handwritten_evaluator"), ("challenger","challenger")):
                manifest[role+"_profile"] = frozen[key]["identifier"]
                manifest[role+"_settings"] = dict(evaluator="handwritten", policy="opponent_response",
                    own_max_actions_per_unit=8, opponent_max_actions_per_unit=8, exploration_profile="greedy",
                    exploration_seed=0, fixed_other_group_actions={}, own_max_plans=4, opponent_max_plans=4)
                profile = json.loads(frozen[key]["configuration"])
                manifest[role+"_settings"].update(profile.get("flags", {}))
                manifest[role+"_search_simulations"] = 8
            turn = dict(turn=1, terran_actions=[], zerg_actions=[], alive_after=alive,
                        terran_search_simulations=8, zerg_search_simulations=8,
                        command_hex_capture_completed=dict(terran=False, zerg=False))
            trace = dict(game_id=game["game_id"], pair_id=opening, winner_agent=winner,
                         termination_reason="elimination", history=[turn],
                         decision_times_ms=[dict(terran=10, zerg=10)])
            matches.append(dict(manifest=manifest, trace=trace))
    return dict(plan_sha256=sha(plan), registry=registry, matches=matches, elapsed_seconds=len(matches),
                started_at=plan["record"]["created_at"])


def import_bundle(controller, plan):
    data = bundle(plan)
    path = controller.root / "bundle.json"
    path.write_text(json.dumps(data, sort_keys=True))
    return controller.import_evidence(plan["record"]["experiment_id"], path, approved_sha256=sha(data))


class OfflineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.controller = Controller(Path(tmp.name))
        self.plans = pair()
        for plan in self.plans:
            self.controller.queue(plan, "fixture")

    def test_cli_import_pins_report_and_replay_without_reserving_or_running(self):
        plan = self.plans[0]
        exp = plan["record"]["experiment_id"]
        data = bundle(plan)
        path = self.controller.root / "bundle.json"
        path.write_text(json.dumps(data, sort_keys=True))
        args = [sys.executable, TOOLS / "research_controller.py", "--root", self.controller.root,
                "import-evidence", exp, path, "--approved-sha256", sha(data)]
        receipt = json.loads(subprocess.check_output(args))
        self.assertEqual(receipt["games"], 16)
        path.unlink()
        report = self.controller.report(exp)
        self.assertEqual(report["sha256"], sha(data))
        self.assertEqual(report["record"]["status"], "completed")
        self.assertEqual(self.controller.replay(exp, report["games"][0]["game_id"]), data["matches"][0]["trace"])
        self.assertEqual(self.controller.status()["mode"], "idle")
        self.assertNotIn("terran_actions", json.dumps(self.controller.rebuild()))
        (self.controller.root / "artifacts" / (exp+":1") / sha(data)).write_text("{}")
        with self.assertRaises(ValueError):
            self.controller.report(exp)

    def test_rejects_unpinned_changed_policy_or_registries_and_duplicate_execution(self):
        from research_resources import Admission, Conditions, Request
        plan = self.plans[1]
        exp = plan["record"]["experiment_id"]
        path = self.controller.root / "untrusted.json"
        for drift in ("digest", "plan", "settings", "conduct", "replay", "registry"):
            with self.subTest(drift=drift):
                data = bundle(plan)
                first = data["matches"][0]
                if drift == "plan":
                    data["plan_sha256"] = sha(self.plans[0])
                if drift == "settings":
                    first["manifest"]["challenger_settings"]["evaluator_settings"] = {"extra":1}
                if drift == "conduct":
                    first["trace"]["history"][0]["illegal_action"] = True
                if drift == "replay":
                    first["trace"]["winner_agent"] = "champion"
                if drift == "registry":
                    data["registry"]["datasets"].append(dict(source_id="reserved", pool="sealed",
                                                             seeds=[first["manifest"]["games"][0]["scenario_seed"]]))
                path.write_text(json.dumps(data, sort_keys=True))
                with self.assertRaises(ValueError):
                    self.controller.import_evidence(exp, path, approved_sha256="0"*64 if drift=="digest" else sha(data))
        import_bundle(self.controller, plan)
        ledger = Admission(self.controller.root, probe=lambda: Conditions(True, False, True, True))
        self.assertEqual(ledger.check(Request(exp, exp+":1", 1, 16, 0)), "duplicate_attempt")

    def test_validated_comparison_accepts_only_a_pinned_external_gate_pass_for_owner_alert(self):
        from ml.tests.test_research_schedule import AC, START
        controller = Controller.new_simulation(self.controller.root / "simulation")
        controller.start("fixture")
        controller.schedule(START, simulation_start=START, conditions=AC)
        previous = None
        for stage, count in (("smoke", 16), ("development", 64), ("screening", 256), ("validation", 1000)):
            plans = pair(stage, stage=stage, count=count)
            from handwritten_arena import identity
            frozen = plans[1]["record"]["frozen_conditions"]
            frozen.update(code_revision=plans[1]["control_revision"],
                          challenger=identity(dict(name="trial", own=4, replies=4, flags=dict(joint_edits=True))))
            spec = plans[1]["iteration"]
            spec.update(approach="defend")
            if previous:
                spec["predecessor"] = previous
                for plan in plans:
                    name = "fresh-" + stage
                    plan["record"]["frozen_conditions"].update(
                        seeds=list(range(990000+count, 990000+count+count//2)), fixture_or_seed_source=name)
                    source = plan["record"]["data_sources"][0]
                    source.update(source_id=name)
                    if stage == "validation":
                        plan["pool"] = "validation"
                        source["role"] = "unfamiliar_evaluation"
            for plan in plans:
                controller.queue(plan, "frozen fixture")
            for plan in plans:
                import_bundle(controller, plan)
            exp = plans[1]["record"]["experiment_id"]
            decision = controller.iterate(dict(trial=exp, findings=[], replays={}, tradeoffs="No declines",
                                               regression_review="Passed"))
            previous = decision["link"]
        self.assertEqual(decision["maturity"], "Validated")
        self.assertFalse(decision["promotion_ready"])
        from research_league import leaderboard
        roster = json.loads((ROOT / "docs/ai/research-league.json").read_text())
        validation = controller.report(exp)
        roster["rules_version"] = validation["record"]["frozen_conditions"]["rules_version"]
        self.assertEqual(leaderboard(roster, [validation])["pool"], "validation")
        self.assertNotIn("Development only", json.dumps(validation))
        from research_dashboard import Dashboard
        snapshot = Dashboard(root=controller.root, roster=roster).summary()
        self.assertEqual(snapshot["pool"], "mixed")
        validation_ids = {"exp-control-validation", "exp-trial-validation"}
        self.assertEqual({row["id"] for row in snapshot["experiments"] if row["pool"] == "validation"},
                         validation_ids)
        self.assertEqual(set(snapshot["leagues"]["validation"]["experiments"]), validation_ids)
        self.assertEqual(set(snapshot["leagues"]["development"]["experiments"]),
                         {f"exp-{arm}-{stage}" for arm in ("control", "trial")
                          for stage in ("smoke", "development", "screening")})
        receipt = dict(gate_version="full-game-v1", verdict="pass", validation=previous,
                       candidate_sha256=sha(decision["candidate"]), conditions_sha256="d"*64)
        path = controller.root / "receipt.json"
        for wrong in (dict(gate_version="phase-1-v1"), dict(verdict="fail"), dict(validation="another"),
                      dict(candidate_sha256="e"*64), dict(games=[]), dict()):
            changed = dict(receipt, **wrong)
            path.write_text(json.dumps(changed, sort_keys=True))
            with self.assertRaises(ValueError):
                controller.confirmation(path, approved_sha256=sha(changed) if wrong else "f"*64)
        args = [sys.executable, TOOLS / "research_controller.py", "--root", controller.root,
                "confirmation", path, "--approved-sha256", sha(receipt)]
        for _ in range(2):
            self.assertEqual(json.loads(subprocess.check_output(args))["maturity"], "Promotion-ready")
        reports = controller.schedule(START, simulation_start=START, conditions=AC)["reports"]
        self.assertEqual([r["kind"] for r in reports].count("qualification"), 1)
        self.assertFalse(controller.schedule(START, simulation_start=START, conditions=AC)["reports"])
        self.assertNotIn("conditions_sha256", json.dumps(controller.status()))
        self.assertEqual(controller.status()["mode"], "running")

    def test_unreviewable_arm_is_rejected_before_publication(self):
        import_bundle(self.controller, self.plans[0])
        trial = self.plans[1]
        exp = trial["record"]["experiment_id"]
        for drift in ("turn", "start"):
            data = bundle(trial)
            if drift == "turn":
                data["matches"][0]["trace"]["history"][0]["turn"] = 99
            else:
                for game in data["matches"][:2]:
                    game["manifest"]["games"][0]["start_sha256"] = "e"*64
            path = self.controller.root / "changed.json"
            path.write_text(json.dumps(data, sort_keys=True))
            with self.assertRaises(ValueError):
                self.controller.import_evidence(exp, path, approved_sha256=sha(data))
        import_bundle(self.controller, trial)
