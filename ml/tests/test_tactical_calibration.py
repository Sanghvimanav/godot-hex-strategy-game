"""Development-only baseline. No measured game dispatch."""
import os
import tempfile
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))
import tactical_calibration as calibration


class CalibrationTest(unittest.TestCase):
    def test_freeze_limits_one_worker_to_fresh_development_pairs(self):
        plan = calibration.freeze("a"*40, "test CPU", "4.6.stable", [20201, 20202], 600)
        self.assertEqual(plan["game_cap"], 4)
        self.assertEqual(plan["worker_count"], 1)
        self.assertEqual(plan["rules_version"], "a"*40)
        self.assertEqual(plan["max_turns"], 60)
        self.assertEqual(plan["roster"]["vanguard_sentinel"]["identity"]["refinement_ms"], 4500)
        self.assertEqual(plan["roster"]["balanced"]["identity"]["deadline_ms"], 5000)
        for seeds, seconds in (([1], 2), ([10001], 10), ([20201]*2, 30), ([], 30),
                               ([20001], 30), ([20201], 3601), ([20201], 0)):
            with self.assertRaises(ValueError):
                calibration.freeze("a"*40, "test CPU", "4.6.stable", seeds, seconds)

    def test_saved_pairs_count_failures_in_cost_and_caps_only_in_sensitivity(self):
        plan = calibration.freeze("a"*40, "test CPU", "4.6.stable", [20201, 20202], 3600)
        games = [
            dict(sentinel="terran", winner="terran", reason="command_hex_capture", turns=7,
                 simulation_usec=100000, usable_examples=14, planning_ms=14000),
            dict(sentinel="zerg", winner="", reason="turn_limit", turns=60,
                 simulation_usec=400000, usable_examples=118, planning_ms=120000),
        ]
        attempts = [dict(seed=20201, elapsed_seconds=2700, example_export_seconds=1, games=games, failure=None),
                    dict(seed=20202, elapsed_seconds=900, games=[], failure="TimeoutExpired")]
        result = calibration.summarize(plan, attempts)
        self.assertEqual(result["games_per_worker_hour"], 2)
        self.assertEqual(result["usable_examples_per_worker_hour"], 132)
        self.assertEqual(result["training_rows"], 0)
        self.assertEqual(result["simulation_seconds"], .5)
        self.assertEqual(result["planning_seconds"], 134)
        self.assertEqual(result["failures"], {20202: "TimeoutExpired"})
        sentinel = result["vanguard_sentinel"]
        self.assertEqual(sentinel["terran"]["wins"], 1)
        self.assertEqual(sentinel["zerg"]["caps"], 1)
        self.assertEqual(sentinel["overall"]["score"], 1)
        self.assertEqual(sentinel["overall"]["caps_as_losses"], .5)
        self.assertEqual(result["balanced"]["zerg"]["losses"], 1)
        self.assertIsNone(result["balanced"]["terran"]["score"])
        self.assertIsNone(calibration.summarize(plan, [])["games_per_worker_hour"])
        with self.assertRaises(ValueError):
            calibration.summarize(plan, attempts * 2)

    def test_plan_does_not_authorize_a_measurement(self):
        plan = calibration.freeze("a"*40, "test CPU", "4.6.stable", [20201], 600)
        with self.assertRaises(PermissionError):
            calibration.run_pair(plan, 20201, Path("/tmp"), "godot", 600)

    @unittest.skipUnless(os.getenv("GODOT"), "requires imported Godot project")
    def test_rebuild_validation_counts_from_saved_fixture_and_reject_edits(self):
        godot = os.environ["GODOT"]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "fixture"
            plan, receipt = calibration.rehearse(folder, godot)
            self.assertEqual(calibration.verify_pair(plan, folder, godot, 30), receipt)
            result = calibration.report(plan, [folder])
            self.assertEqual(result["games"], 2)
            self.assertEqual(result["vanguard_sentinel"]["overall"]["caps"], 2)
            self.assertGreater(result["usable_examples"], 0)
            self.assertGreater(result["elapsed_seconds"], result["simulation_seconds"])
            self.assertGreater(result["example_export_seconds"], 0)
            self.assertLess(result["example_export_seconds"], result["elapsed_seconds"])
            path = folder / "rehearse.json"
            path.write_bytes(path.read_bytes() + b" ")
            with self.assertRaises(ValueError):
                calibration.report(plan, [folder])

    def test_failed_worker_persists_a_charge_without_game_credit(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "worker"
            with self.assertRaises(FileNotFoundError):
                calibration.rehearse(folder, str(folder / "missing-godot"))
            plan = calibration.fixture_plan()
            result = calibration.report(plan, [folder])
            self.assertEqual(result["failures"], {20001: "FileNotFoundError"})
            self.assertEqual(result["games_per_worker_hour"], 0)
            self.assertEqual(result["game_charges"], 2)
            self.assertGreater(result["elapsed_seconds"], 0)
