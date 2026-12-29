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
