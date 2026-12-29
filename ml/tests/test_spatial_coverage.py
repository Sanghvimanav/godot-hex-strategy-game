"""Observable coverage checked against legal synthetic replies."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from ml.tests.test_tactical_training import PROJECT
from spatial_observation import project


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after project import")
class CoverageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "coverage.json"
            subprocess.run([os.environ["GODOT"], "--headless", "--path", PROJECT,
                            "--log-file", path.with_suffix(".log"), "res://tests/spatial_coverage.tscn",
                            "--", path], check=True, timeout=10)
            cls.cases = json.loads(path.read_text())

    def coverage(self, key, case=None):
        import spatial_coverage as coverage
        case = case or self.cases[key]
        sample = project(case["view"], case["inputs"], 1)
        self.assertIn(case["order"], sample["inputs"]["legal_actions"])
        values = coverage.features(sample["state"], sample["inputs"], case["order"], [])
        return dict(zip(coverage.NAMES, values, strict=True))

    def test_crossfire(self):
        self.assertEqual(self.coverage("crossfire"), dict(
            legal_moves=6, active_threats=2, possible_active_damage=2,
            passive_threats=1, possible_passive_damage=1, possible_damage=2, active_support=0, passive_support=0))
        self.assertIn(4, self.cases["crossfire"]["dead"])

    def test_cover_fire_at_retreat_destination(self):
        retreat = self.coverage("retreat")
        self.assertEqual(retreat["active_support"], 0)
        self.assertEqual(retreat["possible_damage"], 1)
        self.assertEqual(self.cases["retreat"]["dead"], [])
        self.assertEqual(self.coverage("protected"), dict(retreat, active_support=1))
        self.assertEqual(self.cases["protected"]["dead"], [4])

    def test_normal_move_arrives_after_fast_passive(self):
        self.assertEqual(self.coverage("late")["possible_passive_damage"], 0)
        self.assertEqual(self.cases["late"]["dead"], [])

    def test_range_and_energy_change_only_visible_attack_coverage(self):
        case = self.cases["crossfire"]
        for change in ("range", "energy", "stun"):
            altered = deepcopy(case)
            shot = altered["inputs"]["capabilities"]["2"]["actions"]["attack_ray"]
            scout = next(u for g in altered["view"]["groups"] for u in g["units"] if u["unit_id"] == 2)
            if change == "range":
                shot["max_range"] = 1
            elif change == "energy":
                shot["energy_consumption"] = 1
                scout.update(energy=0, max_energy=1)
            else:
                scout["effects"] = [dict(kind="Stun", duration=1)]
            altered["view"]["last_seen"]["2"]["unit"] = scout
            self.assertEqual(self.coverage("crossfire", altered), dict(self.coverage("crossfire"),
                active_threats=1, possible_active_damage=1, possible_damage=1))

    def test_live_parity_for_every_legal_order(self):
        import spatial_coverage as coverage
        for case in self.cases.values():
            self.assertEqual(case["names"], list(coverage.NAMES))
            orders = case["inputs"]["legal_actions"]
            for order, live in zip(orders, case["live"], strict=True):
                self.assertEqual(live, coverage.features(case["view"], case["inputs"], order, []))

    def test_hidden_enemy_does_not_count_as_visible_coverage(self):
        for key in ("hidden_a", "hidden_b"):
            self.assertEqual(self.coverage(key)["possible_damage"], 0)
        self.assertEqual(self.cases["hidden_a"]["live"], self.cases["hidden_b"]["live"])

    def test_passive_contact_support_and_active_support_are_alternatives(self):
        supported = self.coverage("marine")
        self.assertEqual(supported, dict(self.coverage("retreat"), active_support=1, passive_support=1))
        self.assertEqual(self.cases["marine"]["dead"], [4])
