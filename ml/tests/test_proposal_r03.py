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
