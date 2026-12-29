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
