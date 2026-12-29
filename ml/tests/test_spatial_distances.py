"""Distance explanations for synthetic tactical replays."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from ml.tests.test_tactical_training import PROJECT
from spatial_observation import project


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after project import")
class DistanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "distances.json"
            subprocess.run([os.environ["GODOT"], "--headless", "--path", PROJECT,
                            "--log-file", path.with_suffix(".log"), "res://tests/spatial_distances.tscn",
                            "--", path], check=True, timeout=15)
            cls.cases = json.loads(path.read_text())

    def test_rotated_move_in_both_seats(self):
        import spatial_distances as distances
        for side in ("terran", "zerg"):
            case = self.cases[side][0]
            row = project(case["view"], case["inputs"], 1)
            move, = (a for a in row["inputs"]["legal_actions"]
                     if a["unit_id"] == case["actor"] and a["path"] and a["end_point"] == [0, 0])
            values = distances.features(row["state"], row["inputs"], move, [])
            self.assertEqual(dict(zip(distances.NAMES, values, strict=True)), {
                "before_home": 5, "before_goal": 7, "before_defender": 2, "before_teammate": 1,
                "after_home": 6, "after_goal": 6, "after_defender": 1, "after_teammate": 2,
                "target_home": 6, "target_goal": 6, "target_defender": 1, "target_teammate": 2,
            })

    def test_live_features_match_replay_with_a_moving_teammate(self):
        import spatial_distances as distances
        for side in ("terran", "zerg"):
            case = self.cases[side][0]
            self.assertEqual(case["names"], list(distances.NAMES))
            inputs = case["inputs"]
            self.assertIn(case["ally"], inputs["legal_actions"])
            for order, live in zip(inputs["legal_actions"], case["live"], strict=True):
                expected = distances.features(case["view"], inputs, order, [case["ally"]])
                self.assertEqual(live, expected)
                if order["unit_id"] == case["actor"] and order["end_point"] == [0, 0]:
                    self.assertEqual(dict(zip(distances.NAMES, live))["after_teammate"], 1)

    def test_shot_preserves_position_as_defender_moves_or_disappears(self):
        for side, direction in (("terran", 1), ("zerg", -1)):
            visible, closer, hidden_a, hidden_b = self.cases[side]

            def stationary(case, target):
                row = project(case["view"], case["inputs"], 1)
                match, = (live for a, live in zip(row["inputs"]["legal_actions"], case["live"], strict=True)
                          if a["unit_id"] == case["actor"] and not a["path"] and a["end_point"] == target)
                return match

            self.assertEqual(stationary(visible, [direction, 0]), [5, 7, 2, 1] * 3)
            target = [0, -direction]
            self.assertEqual(stationary(visible, target), [5, 7, 2, 1] * 2 + [7, 6, 0, 1])
            self.assertEqual(stationary(closer, target), [5, 7, 1, 1] * 2 + [7, 6, 1, 1])
            self.assertEqual(stationary(hidden_a, target), [5, 7, -1, 1] * 2 + [7, 6, -1, 1])
            self.assertEqual(hidden_a["live"], hidden_b["live"])

    def test_verified_pair_explains_every_order_in_source_order(self):
        from ml.tests.test_tactical_training import synthetic_pair
        from tactical_training import export_pair, verify_pair
        from spatial_distances import explain
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        godot = os.environ["GODOT"]
        args = folder, synthetic_pair(folder, godot), godot, self.enterContext((folder / "verify.log").open("w"))
        pair = verify_pair(export_pair(*args), *args)
        for row in pair["rows"][:2]:
            orders = row["inputs"]["legal_actions"]
            explanations = explain(row)
            self.assertEqual([entry["order"] for entry in explanations], orders)
            for entry in explanations:
                values = entry["distances"]
                self.assertEqual(values["before_defender"], -1)
                if not entry["order"]["path"]:
                    self.assertEqual(values["before_goal"], values["after_goal"])
