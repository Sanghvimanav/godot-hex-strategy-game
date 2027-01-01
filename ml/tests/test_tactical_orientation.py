"""Invented tactical starts only."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))
from tactical_orientation import is_half_turn


def start(terran_command, zerg_command, terran, zerg):
    def group(name, ids, types, cells):
        return dict(name=name, resources={}, units=[
            dict(unit_id=i, def_path=f"res://src/unit/definitions/{kind}.tres", cell=cell)
            for i, kind, cell in zip(ids, types, cells, strict=True)
        ])

    return dict(hex_radius=6, tile_resources={},
                command_hexes=dict(terran=terran_command, zerg=zerg_command),
                groups=[group("terran", (1, 2, 3), ("marine", "scout", "excavator"), terran),
                        group("zerg", (4, 5, 6), ("zergling", "hydralisk", "shardling"), zerg)])


class OrientationTest(unittest.TestCase):
    def setUp(self):
        self.first = start([6, 0], [-6, 0], [[4, -1], [2, 1], [3, 0]],
                           [[-3, 1], [-4, 0], [-2, -2]])
        self.second = start([-6, 0], [6, 0], [[-4, 1], [-2, -1], [-3, 0]],
                            [[3, -1], [4, 0], [2, 2]])

    def test_only_rotated_commands_match(self):
        self.assertTrue(is_half_turn(self.first, self.second))
        self.assertFalse(is_half_turn(self.first, deepcopy(self.first)))
        self.second["command_hexes"] = self.first["command_hexes"]
        self.assertFalse(is_half_turn(self.first, self.second))

    def test_placement_follows_identity_in_any_order(self):
        reordered = deepcopy(self.second)
        reordered["groups"].reverse()
        reordered["groups"][0]["units"].reverse()
        before = deepcopy(reordered)
        self.assertTrue(is_half_turn(self.first, reordered))
        self.assertEqual(reordered, before)
        a, b, _ = reordered["groups"][0]["units"]
        for field in ("cell", "def_path", "unit_id"):
            with self.subTest(field=field):
                a[field], b[field] = b[field], a[field]
                self.assertFalse(is_half_turn(self.first, reordered))
                a[field], b[field] = b[field], a[field]
        reordered["groups"][0]["name"], reordered["groups"][1]["name"] = "terran", "zerg"
        self.assertFalse(is_half_turn(self.first, reordered))

    def test_matching_invalid_starts_are_not_a_resource_free_3v3(self):
        for defect in ("missing id", "duplicate id", "missing unit", "tiles", "stores",
                       "duplicate faction", "missing type"):
            with self.subTest(defect=defect):
                pair = deepcopy((self.first, self.second))
                for state in pair:
                    group = state["groups"][1]
                    unit = group["units"][0]
                    if defect == "missing id":
                        del unit["unit_id"]
                    elif defect == "duplicate id":
                        unit["unit_id"] = 1
                    elif defect == "missing unit":
                        group["units"].pop()
                    elif defect == "tiles":
                        state["tile_resources"]["0,0"] = 1
                    elif defect == "stores":
                        group["resources"]["minerals"] = 1
                    elif defect == "duplicate faction":
                        group["name"] = "terran"
                    else:
                        del unit["def_path"]
                self.assertFalse(is_half_turn(*pair))
        self.second["hex_radius"] = 7
        self.assertFalse(is_half_turn(self.first, self.second))
