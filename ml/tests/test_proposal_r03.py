"""R03 exercises the synthetic comparison only."""
import os
from pathlib import Path
import tempfile
import unittest

from ml.tests.test_tactical_corpus import synthetic_corpus


class PlanTest(unittest.TestCase):
    def test_r03_freezes_whole_model_contrasts_and_excludes_tactical_maps(self):
        from proposal_r03 import r03_plan

        plan = r03_plan()
        self.assertEqual(plan["status"], "planned")
        frozen = plan["frozen_conditions"]
        self.assertEqual(frozen["limits"]["measured_games"], 0)
        self.assertEqual(frozen["representation"]["question_id"], "R03")
        arms = frozen["controls"]["arms"]
        self.assertEqual([arms[key]["parameters"] for key in ("A", "B", "C0")], [19, 49, 30780])
        self.assertEqual(arms["C0"]["channels"], ["unseen", "empty", "own", "enemy", "home", "goal"])
        self.assertTrue(arms["C0"]["attention"])


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after import")
class RehearsalTest(unittest.TestCase):
    def test_matched_fits_reach_cpu_and_diagnostics_in_both_contrasts(self):
        from proposal_r03 import r03_plan, rehearse_r03

        godot = os.environ["GODOT"]
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with (folder / "verify.log").open("w") as log:
            corpus = synthetic_corpus(folder, godot, log)
        plan = r03_plan()
        report = rehearse_r03(plan, godot, folder, corpus)
        self.assertEqual(report["corpus_sha256"], corpus.sha256)
        self.assertEqual(set(report["arms"]), {"A", "B", "C0"})
        for arm in report["arms"].values():
            self.assertGreater(arm["fit_seconds"], 0)
            self.assertEqual(set(arm["parity"]), {"terran", "zerg"})
            for seat in arm["parity"].values():
                self.assertGreater(seat["simulations"], 0)
                self.assertGreater(seat["inference_usec"], 0)
            self.assertTrue(arm["probes"]["friendly_support"]["expected_switch"])
            self.assertFalse(arm["probes"]["sighting_age"]["expected_switch"])
        self.assertEqual(set(report["matched"]), {"C0 vs A", "C0 vs B"})
        for comparison in report["matched"].values():
            self.assertEqual(set(comparison), {"terran", "zerg"})
        for comparison in report["diagnostics"].values():
            self.assertEqual(set(comparison), {"movement_range", "energy", "defender_distance",
                                               "friendly_support", "sighting_age"})
            self.assertTrue(comparison["movement_range"]["expected_switch"])
            self.assertFalse(comparison["defender_distance"]["expected_switch"])
        self.assertIsNone(report["match_score"])
        self.assertIsNone(report["uncertainty"])
        self.assertEqual(plan["measurements"], [])
