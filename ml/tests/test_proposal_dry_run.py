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
