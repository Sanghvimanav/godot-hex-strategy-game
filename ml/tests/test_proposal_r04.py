"""Plan and rehearsal checks for the matched proposal slot ablation."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from ml.tests.test_tactical_corpus import synthetic_corpus


class SlotPlanTest(unittest.TestCase):
    def test_r04_freezes_three_slot_controls_and_cannot_be_activated(self):
        from proposal_r04 import r04_plan, rehearse_r04
        record = json.loads(json.dumps(r04_plan()))
        self.assertEqual(record["status"], "planned")
        self.assertEqual(record["measurements"], [])
        frozen = record["frozen_conditions"]
        self.assertEqual(frozen["representation"]["question_id"], "R04")
        self.assertEqual(frozen["controls"]["slots"], ["enabled", "disabled"])
        self.assertEqual(frozen["controls"]["models"], ["A", "B", "C0"])
        self.assertEqual(frozen["limits"]["measured_games"], 0)
        frozen["limits"]["measured_games"] = 2
        with self.assertRaisesRegex(ValueError, "plan"):
            rehearse_r04(record, None, None, None)


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after import")
class SlotReplayTest(unittest.TestCase):
    def test_each_model_replays_both_seats_without_scoring_caps(self):
        from proposal_r04 import r04_plan, rehearse_r04
        godot = os.environ["GODOT"]
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with (folder / "verify.log").open("w") as log:
            corpus = synthetic_corpus(folder, godot, log)
        record = r04_plan()
        report = rehearse_r04(record, godot, folder, corpus)
        self.assertEqual(report["experiment_id"], record["experiment_id"])
        self.assertEqual(set(report["models"]), {"A", "B", "C0"})
        for model in report["models"].values():
            counts = model["counts"]
            self.assertEqual(counts["decisions"], 2)
            self.assertEqual(counts["proposed"], 2)
            self.assertEqual(counts["fallback"], 0)
            self.assertEqual(counts["direct"] + counts["indirect"] + counts["unchanged"], 2)
            self.assertLessEqual(counts["inserted"], 2)
            self.assertLessEqual(counts["pruned"], 2)
            self.assertEqual(set(model["seats"]), {"terran", "zerg"})
            for row in model["seats"].values():
                self.assertGreater(row["legal_count"], 3)
                self.assertGreater(row["work"]["simulations"], 0)
                self.assertGreater(row["disabled"]["simulations"], 0)
            self.assertTrue(Path(model["replay"]["path"]).is_file())
            self.assertIsNone(model["full_game_score"])
        self.assertEqual(record["measurements"], [])
