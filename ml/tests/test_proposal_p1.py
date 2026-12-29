"""Check all P1 comparisons together without activating a measured run."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from ml.tests.test_tactical_corpus import synthetic_corpus


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after import")
class P1Test(unittest.TestCase):
    def test_disabled_puzzles_supply_a_reference_for_both_seats(self):
        from proposal_p1 import puzzle_report

        skills = puzzle_report(os.environ["GODOT"], None)
        self.assertEqual(len(skills), 10)
        for side in ("terran", "zerg"):
            self.assertEqual(skills["command_race"][side]["proposal"], {})
            self.assertTrue(skills["flanking"][side]["reply"])

    def test_matched_rehearsals_include_replayed_command_finishes_without_scoring_caps(self):
        from proposal_p1 import plans, rehearse_p1

        godot = os.environ["GODOT"]
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        records = plans()
        with (folder / "verify.log").open("w") as log:
            corpus = synthetic_corpus(folder, godot, log)
        report = rehearse_p1(records, godot, folder, corpus)
        self.assertEqual(set(report["reports"]), {"R01", "R02", "R03", "R04"})
        self.assertIsNone(report["recommendation"])
        for name in ("A", "B", "C0"):
            slot = report["reports"]["R04"]["models"][name]
            self.assertEqual(report["puzzles"][name]["retreat"]["zerg"]["proposal"]["sha256"],
                             slot["checkpoint_sha256"])
            self.assertEqual(slot["counts"]["decisions"], 2)
            self.assertEqual(report["caps"][name], 2)
            pair = json.loads(Path(report["terminal"][name]["path"]).read_bytes())
            self.assertEqual([game["challenger_group"] for game in pair["games"]], ["terran", "zerg"])
            for game in pair["games"]:
                self.assertEqual(game["termination_reason"], "command_hex_capture")
                self.assertEqual(game["history"][0]["learned"]["sha256"], slot["checkpoint_sha256"])
        for record in records.values():
            self.assertEqual(record["status"], "planned")
            self.assertEqual(record["measurements"], [])
