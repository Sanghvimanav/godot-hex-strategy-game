"""R02 uses only exposed synthetic fixtures and temporary checkpoints."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from ml.tests.test_tactical_corpus import synthetic_corpus


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after import")
class R02Test(unittest.TestCase):
    def test_disabled_probe_distinguishes_command_race_from_stable_defense(self):
        from proposal_r02 import paired_probes
        pairs = paired_probes(os.environ["GODOT"], None)
        race = pairs["movement_range"]
        self.assertTrue(race["expected_switch"])
        self.assertTrue(race["before"]["best_outcome"]["draw"])
        self.assertEqual(race["after"]["best_outcome"]["winner"], "terran")
        self.assertIsNone(race["prediction_changed"])
        self.assertFalse(pairs["sighting_age"]["expected_switch"])

    def test_r02_freezes_and_checks_both_arms_before_reporting_paired_responses(self):
        from proposal_r02 import r02_plan, rehearse_r02

        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        godot = os.environ["GODOT"]
        with (folder / "verify.log").open("w") as log:
            corpus = synthetic_corpus(folder, godot, log)
        plan = r02_plan()
        altered = json.loads(json.dumps(plan))
        altered["frozen_conditions"]["controls"]["expected_switch"]["energy"] = False
        with self.assertRaisesRegex(ValueError, "plan"):
            rehearse_r02(altered, godot, folder, corpus)
        report = rehearse_r02(plan, godot, folder, corpus)
        self.assertEqual(plan["measurements"], [])
        self.assertEqual(plan["status"], "planned")
        self.assertNotEqual(report["A"]["sha256"], report["B"]["sha256"])
        self.assertEqual(report["corpus_sha256"], corpus.sha256)
        for arm, width in (("A", 19), ("B", 49)):
            model = json.loads(Path(report[arm]["path"]).read_bytes())
            self.assertEqual(len(model["feature_order"]), width)
            self.assertEqual(model["datasets"], report["datasets"])
            self.assertEqual(set(report["parity"][arm]), {"terran", "zerg"})
            pairs = report["pairs"][arm]
            self.assertEqual(len(pairs), 5)
            self.assertFalse(pairs["energy"]["unnecessary_switch"])
            self.assertFalse(pairs["defender_distance"]["missed_response"])
            for pair in pairs.values():
                for row in (pair["before"], pair["after"]):
                    self.assertEqual(row["proposal"]["sha256"], report[arm]["sha256"])
                    self.assertTrue(row["selected"])
                    self.assertTrue(row["reply"])
