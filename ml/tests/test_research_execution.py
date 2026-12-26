"""Opt in with GODOT for the two isolated, local-only mirrored fixtures."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "hex-strategy-game/tools"
sys.path.insert(0, str(TOOLS))
from research_controller import Controller
from research_resources import Conditions, Admission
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
        runs = []
        for _ in range(2):
            controller = self.queue(plan)
            controller.execute(exp, godot=os.environ["GODOT"], probe=safe)
            report = Controller(controller.root).report(exp)
            validate_record(report["record"])
            self.assertEqual(report["record"]["status"], "completed")
            self.assertEqual(report["record"]["promotion_gate"]["state"], "diagnostic_only")
            self.assertNotIn("terran_actions", json.dumps(report))
            games = report["games"]
            self.assertEqual([g["challenger_group"] for g in games], ["terran", "zerg"])
            self.assertEqual(games[0]["start_sha256"], games[1]["start_sha256"])
            orders = []
            for game in games:
                trace = controller.replay(exp, game["game_id"])
                self.assertEqual(game["turns_played"], len(trace["history"]))
                orders.append((game["winner_agent"], [(t["terran_actions"], t["zerg_actions"])
                                                      for t in trace["history"]]))
            runs.append(orders)
            usage = Admission(controller.root, probe=safe).report()
            self.assertEqual(usage["games"]["used"], 2)
            self.assertGreater(usage["seconds"]["used"], 0)
            self.assertEqual(usage["seconds"]["reserved"], 0)
        self.assertEqual(runs[0], runs[1])
