"""Only temporary fixtures. A planned record cannot carry measured evidence."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from ml.tests.test_tactical_corpus import synthetic_corpus


class RecordTest(unittest.TestCase):
    def test_r01_is_a_versioned_plan_and_rejects_changed_controls(self):
        from proposal_dry_run import r01_plan, validate
        from experiment_records import validate_record

        expected = r01_plan()
        record = json.loads(json.dumps(expected))
        validate_record(record)
        self.assertEqual(record["status"], "planned")
        self.assertEqual(record["measurements"], [])
        self.assertEqual(record["frozen_conditions"]["representation"]["parameters"], 19)
        self.assertEqual(validate(record, expected), record)
        record["frozen_conditions"]["seeds"][0] = 10203
        with self.assertRaisesRegex(ValueError, "plan"):
            validate(record, expected)


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after import")
class RehearsalTest(unittest.TestCase):
    def test_uniform_repetition_preserves_orders_without_claiming_a_measured_result(self):
        from proposal_dry_run import r01_plan, rehearse_r01
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        godot = os.environ["GODOT"]
        with (folder / "verify.log").open("w") as log:
            corpus = synthetic_corpus(folder, godot, log)
        plan = r01_plan()
        report = rehearse_r01(plan, godot, folder, corpus)
        self.assertEqual(report["audit"]["train"], [2, 2])
        self.assertEqual(report["audit"]["holdout"], [2, 2])
        self.assertEqual(report["A"]["rows"], 2)
        self.assertEqual(report["repeated"]["rows"], 4)
        self.assertNotEqual(report["A"]["sha256"], report["repeated"]["sha256"])
        self.assertEqual(set(report["matched"]), {"terran", "zerg"})
        for seat in report["matched"].values():
            self.assertAlmostEqual(seat["score_delta"], 0)
            self.assertFalse(seat["orders_changed"])
        self.assertIsNone(report["historical"]["data_effect"])
        self.assertEqual(plan["measurements"], [])
