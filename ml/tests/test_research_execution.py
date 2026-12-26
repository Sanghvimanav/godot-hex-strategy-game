"""Opt in with GODOT for the two isolated, local-only mirrored fixtures."""
import json
import os
import signal
import time
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "hex-strategy-game/tools"
sys.path.insert(0, str(TOOLS))
from research_controller import Controller
from research_resources import Conditions, Admission, Request
from handwritten_arena import identity
from experiment_records import validate_record


def fixture():
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    plan = json.loads((ROOT / "docs/ai/research-plan.json").read_text())
    plan.update(control_revision="git:" + sha, opponents=["control@git:" + sha],
                budget=dict(games=2, compute_seconds=180, usd=0), stop_points=[2])
    record = plan["record"]
    record["data_sources"][0]["source_id"] = "balanced-seven"
    frozen = record["frozen_conditions"]
    frozen.update(code_revision="git:" + sha, rules_version=sha, fixture_or_seed_source="balanced-seven",
                  seeds=[17539], challenger=identity(dict(name="trial", own=1, replies=1)),
                  handwritten_evaluator=identity(dict(name="control", own=1, replies=1)))
    frozen["execution"]["decision_time_budget_ms"] = 5000
    return plan


def safe():
    return Conditions(True, False, False, True)


class ResearchExecutionTests(unittest.TestCase):
    def queue(self, plan):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        controller = Controller(Path(tmp.name).resolve())
        controller.dry_run(plan)
        controller.queue(plan, "isolated fixture")
        controller.start("fixture only")
        return controller

    @unittest.skipUnless(os.getenv("GODOT"), "set GODOT to run tiny local Arena fixture twice")
    def test_mirrored_orders_and_results_reproduce(self):
        plan = fixture()
        exp = plan["record"]["experiment_id"]
        # A temporary clone gives only the trial search a recognizable diagnostic.
        # No commits or indices in the user's repository are touched.
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        clone = Path(workspace.name)
        subprocess.run(["git", "clone", "--local", "--quiet", "--no-checkout", ROOT, clone], check=True)
        path = "hex-strategy-game/src/simulation/pure_state_opponent_response_search.gd"
        subprocess.run(["git", "read-tree", "HEAD"], cwd=clone, check=True)
        subprocess.run(["git", "checkout", "--", path], cwd=clone, check=True)
        script = clone / path
        script.write_text(script.read_text().replace('"best_worst_case_score": float(',
                                                     '"best_worst_case_score": 12345678.0 + float('))
        subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                        "commit", "--quiet", "-m", "Synthetic trial marker", "--", path], cwd=clone, check=True)
        trial = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=clone, text=True).strip()
        plan["record"]["frozen_conditions"]["code_revision"] = "git:" + trial
        runs = []
        for _ in range(2):
            controller = self.queue(plan)
            with patch.dict(os.environ, GIT_DIR=str(clone / ".git")):
                controller.execute(exp, godot=os.environ["GODOT"], probe=safe)
            report = Controller(controller.root).report(exp)
            validate_record(report["record"])
            self.assertEqual(report["record"]["status"], "completed")
            pipeline = report["record"]["pipeline"]
            self.assertGreater(pipeline["cycles"][0]["started_at"], plan["record"]["pipeline"]["started_at"])
            self.assertEqual(pipeline["started_at"], pipeline["cycles"][0]["started_at"])
            self.assertEqual(report["record"]["promotion_gate"]["state"], "diagnostic_only")
            self.assertNotIn("terran_actions", json.dumps(report))
            games = report["games"]
            self.assertEqual([g["challenger_group"] for g in games], ["terran", "zerg"])
            self.assertEqual(games[0]["start_sha256"], games[1]["start_sha256"])
            orders = []
            for game in games:
                trace = controller.replay(exp, game["game_id"])
                self.assertEqual(game["turns_played"], len(trace["history"]))
                for turn in trace["history"]:
                    self.assertGreater(turn[game["challenger_group"] + "_worst_case_score"], 10000000)
                    self.assertLess(turn[game["champion_group"] + "_worst_case_score"], 10000000)
                orders.append((game["winner_agent"], [(t["terran_actions"], t["zerg_actions"])
                                                      for t in trace["history"]]))
            runs.append(orders)
            artifacts = controller.root / "artifacts" / game["attempt"]
            (artifacts / game["replay"]).write_text("{}")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                controller.replay(exp, game["game_id"])
            (artifacts / report["sha256"]).write_text("{}")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                controller.report(exp)
            usage = Admission(controller.root, probe=safe).report()
            self.assertEqual(usage["games"]["used"], 2)
            self.assertGreater(usage["seconds"]["used"], 0)
            self.assertEqual(usage["seconds"]["reserved"], 0)
        self.assertEqual(runs[0], runs[1])

    def test_cli_reports_unknown_experiment_without_exposing_trace(self):
        controller = self.queue(fixture())
        for args in (["report", "exp-unknown"], ["replay", "exp-unknown", "../private"]):
            result = subprocess.run([sys.executable, TOOLS / "research_controller.py",
                                     "--root", controller.root, *args], capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(json.loads(result.stderr), {"error": "Unknown experiment"})

    def test_unsafe_or_unverified_machine_never_launches(self):
        for probe, reason in [(lambda: None, "unverified_conditions"),
                              (lambda: Conditions(True, True, True, True), "battery")]:
            plan = fixture()
            controller = self.queue(plan)
            with self.assertRaisesRegex(ValueError, reason):
                controller.execute(plan["record"]["experiment_id"], godot="missing", probe=probe)
            self.assertEqual(Admission(controller.root, probe=probe).report()["seconds"]["used"], 0)

    def test_stop_during_worker_reaps_and_releases_capacity(self):
        plan = fixture()
        controller = self.queue(plan)
        exp = plan["record"]["experiment_id"]
        worker = controller.root / "fixture"
        worker.write_text("#!/bin/sh\ntouch running\nexec sleep 15\n")
        worker.chmod(0o700)

        def stop_during_import():
            if list(controller.root.glob("*/running")):
                controller.stop("fixture interruption")
            return safe()

        with self.assertRaisesRegex(ValueError, "stopped"):
            controller.execute(exp, godot=str(worker), probe=stop_during_import)
        self.assertEqual(controller.status()["mode"], "stopped")
        self.assertEqual(Admission(controller.root, probe=safe).report()["seconds"]["reserved"], 0)
        partial = controller.report(exp)
        self.assertEqual(partial["games"], [])
        self.assertEqual(validate_record(partial["record"])["status"], "invalidated")

    def test_time_cap_settles_even_when_no_game_fits(self):
        plan = fixture()
        plan["budget"]["compute_seconds"] = 1
        plan["seconds_per_game"] = 0.5
        controller = self.queue(plan)
        with self.assertRaisesRegex(ValueError, "attempt_seconds"):
            controller.execute(plan["record"]["experiment_id"], godot="missing", probe=safe)
        report = Admission(controller.root, probe=safe).report()
        self.assertEqual(report["seconds"]["reserved"], 0)
        self.assertEqual(report["seconds"]["used"], 1)
        self.assertEqual(report["games"]["used"], 0)

    def test_rejects_nonpublic_or_inconsistent_inputs_before_reservation(self):
        for change in ("sealed", "unregistered", "different-budget", "one-sided-depth", "different-rules", "stop-point"):
            plan = fixture()
            frozen = plan["record"]["frozen_conditions"]
            if change == "sealed":
                plan["pool"] = "sealed"
            elif change == "unregistered":
                frozen["seeds"] = [11]
            elif change == "different-budget":
                frozen["challenger"] = identity(dict(name="trial", own=2, replies=1))
            elif change == "one-sided-depth":
                frozen["challenger"] = identity(dict(name="trial", own=1, replies=1, flags={"selective_depth": True}))
            elif change == "different-rules":
                frozen["rules_version"] = "old"
            else:
                frozen["seeds"] = [1701, 17539]
                plan["stop_points"] = [2, 4]
                plan["budget"]["games"] = 4
            with self.subTest(change=change), self.assertRaises(ValueError):
                controller = self.queue(plan)
                controller.execute(plan["record"]["experiment_id"], godot="missing", probe=safe)

    def test_comparison_rejects_mismatched_state_or_faction(self):
        import arena_comparison
        source = ROOT / "docs/ai/t06/exp-t06-handwritten/manifest.json"
        first, second = json.loads(source.read_text())["games"][:2]
        first["start_sha256"] = second["start_sha256"] = "a"*64
        arena_comparison.verify_pair(first, second)
        for bad in (dict(second, start_sha256="b"*64), first,
                    dict(second, variation_seed=0), dict(second, max_turns=0)):
            with self.assertRaises(ValueError):
                arena_comparison.verify_pair(first, bad)

    def test_private_root_required(self):
        plan = fixture()
        controller = self.queue(plan)
        controller.root.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "private"):
            controller.execute(plan["record"]["experiment_id"], probe=safe, godot="missing")

    def test_stop_inside_game_charges_launch_and_preserves_stop(self):
        plan = fixture()
        controller = self.queue(plan)
        exp = plan["record"]["experiment_id"]
        worker = controller.root / "fixture"
        worker.write_text("#!/bin/sh\ncase \"$*\" in *--import*) exit 0;; esac\ntouch playing\nexec sleep 15\n")
        worker.chmod(0o700)

        def stop_during_game():
            if list(controller.root.glob("*/playing")):
                controller.stop("operator interruption")
            return safe()

        with self.assertRaisesRegex(ValueError, "stopped"):
            controller.execute(exp, godot=str(worker), probe=stop_during_game)
        self.assertEqual(Controller(controller.root).status()["mode"], "stopped")
        usage = Admission(controller.root, probe=safe).report()
        self.assertEqual(usage["games"]["used"], 1)
        self.assertEqual(usage["games"]["reserved"], 0)
        self.assertEqual(controller.report(exp)["games"], [])

    def test_manifest_is_provisional_until_successful_settlement(self):
        plan = fixture()
        controller = self.queue(plan)
        exp = plan["record"]["experiment_id"]
        attempt = exp + ":1"
        admission = Admission(controller.root, probe=safe)
        admission.reserve(Request(exp, attempt, 180, 2, 0))
        controller.link_evidence(exp, attempt, "arena:" + "a"*64, "Pending settlement")
        self.assertEqual(controller.report(exp)["record"]["status"], "in_progress")
        admission.finish(attempt, seconds=181, games=2, failed=True, settle_overrun=True)
        result = Controller(controller.root).report(exp)
        self.assertEqual(validate_record(result["record"])["status"], "invalidated")
        self.assertNotIn("sha256", result)

    def test_simultaneous_capture_requires_draw_and_matching_trace_reason(self):
        from research_execution import verify
        plan = fixture()
        source = ROOT / "docs/ai/t06/exp-t06-handwritten/manifest.json"
        manifest = json.loads(source.read_text())
        sha = plan["control_revision"][4:]
        game = manifest["games"][0]
        pair = "scout_kite-s17539"
        game.update(pair_id=pair, game_id=pair + "-challenger-terran", base_scenario_id="scout_kite",
                    scenario_seed=17539, max_turns=12, start_sha256="a"*64, final_sha256="b"*64)
        manifest.update(games=[game], games_requested=1, counts={"draw": 1}, preset="validation",
                        termination_counts={"simultaneous_command_hex_capture": 1}, code_revision=sha,
                        rules_version=sha, champion_profile="control", challenger_profile="trial")
        for role in ("champion", "challenger"):
            manifest[role + "_settings"].update(own_max_plans=1, opponent_max_plans=1)
            manifest[role + "_search_simulations"] = game[role + "_search"]["simulations"] = 6
        trace = dict(game_id=game["game_id"], pair_id=pair, winner_agent="draw",
                     termination_reason="simultaneous_command_hex_capture",
                     history=[dict(terran_actions=[], zerg_actions=[], terran_search_simulations=1,
                                   zerg_search_simulations=1)]*6, decision_times_ms=[dict(terran=1, zerg=1)]*6)
        verify(plan, game["game_id"], manifest, trace)
        with self.assertRaises(ValueError):
            verify(plan, game["game_id"], manifest, dict(trace, termination_reason="elimination"))
        manifest.update(counts={"challenger": 1})
        game.update(winner_agent="challenger", winner_group="terran")
        with self.assertRaises(ValueError):
            verify(plan, game["game_id"], manifest, dict(trace, winner_agent="challenger"))

    def test_uncertainty_counts_mirrored_openings_once(self):
        from research_execution import complete
        games = [dict(game_id=str(i), pair_id="first", replay="a"*64, winner_agent=winner)
                 for i, winner in enumerate(("challenger", "champion"))]

        def uncertainty():
            record = complete(fixture(), games, "2026-09-24T00:00:00Z", 1)
            return record["measurements"][0]["raw_metrics"]["uncertainty"]

        self.assertEqual(uncertainty(), dict(unit="opening", n=1, status="insufficient_sample",
                                             caps_as_losses_standard_error=None))
        games.extend(dict(game_id=str(i+2), pair_id="second", replay="b"*64, winner_agent="unresolved")
                     for i in range(2))
        self.assertEqual(uncertainty(), dict(unit="opening", n=2, status="descriptive",
                                             caps_as_losses_standard_error=0.25))

    def test_family_and_turn_limits_match_the_arena_suite(self):
        import ast
        import re
        from research_execution import FAMILIES, CAPS
        suite = (TOOLS.parent / "src/simulation/pure_state_arena_suite.gd").read_text()

        def constant(name):
            declaration = re.search(r"^const " + name + r" := (.*?)(?=\n(?:const |\n))", suite, re.M | re.S)
            return ast.literal_eval(declaration.group(1))

        families = constant("SCENARIO_FAMILIES")
        limits = constant("FAMILY_MAX_TURNS")
        allowance = constant("ARENA_TURN_ALLOWANCE")
        self.assertEqual(list(FAMILIES), families)
        self.assertEqual(list(CAPS), [limits[name] + allowance for name in families])

    def test_import_cannot_outlive_controller_or_deadline(self):
        for interruption in (signal.SIGTERM, signal.SIGKILL, signal.SIGSTOP):
            with self.subTest(interruption=interruption):
                plan = fixture()
                plan.update(seconds_per_game=1)
                plan["budget"]["compute_seconds"] = 8
                controller = self.queue(plan)
                worker = controller.root / "fixture"
                worker.write_text("#!/bin/sh\necho $$ > ../worker.pid\nexec sleep 20\n")
                worker.chmod(0o700)
                parent = subprocess.Popen([sys.executable, "-c", """
import sys
from pathlib import Path
from research_controller import Controller
from research_resources import Conditions
Controller(Path(sys.argv[1])).execute(sys.argv[2], godot=sys.argv[3],
                                      probe=lambda: Conditions(True, False, False, True))
""", controller.root, plan["record"]["experiment_id"], worker], cwd=TOOLS)
                pid = None
                try:
                    marker = controller.root / "worker.pid"
                    until = time.monotonic() + 5
                    while not marker.exists() and time.monotonic() < until:
                        time.sleep(0.05)
                    pid = int(marker.read_text())
                    parent.send_signal(interruption)
                    until = time.monotonic() + (8 if interruption == signal.SIGSTOP else 2)
                    while time.monotonic() < until:
                        try:
                            os.kill(pid, 0)
                        except ProcessLookupError:
                            pid = None
                            break
                        time.sleep(0.05)
                    self.assertIsNone(pid, "Godot worker survived parent exit or deadline")
                finally:
                    parent.kill()
                    parent.wait()
                    if pid:
                        try:
                            os.kill(pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
