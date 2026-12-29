"""Synthetic Command races and observable timing features."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from ml.tests.test_tactical_training import PROJECT
from spatial_encoding import encode
from spatial_observation import project


class SharedCommandTest(unittest.TestCase):
    def test_duplicate_unit_still_rejected(self):
        unit = dict(unit_id=1, cell=[0, 0])
        state = dict(observer_group="terran", hex_radius=2, last_seen={},
                     command_hexes={"terran": [2, 0], "zerg": [-2, 0]},
                     groups=[dict(name="terran", units=[unit, unit]), dict(name="zerg", units=[])])
        inputs = dict(capabilities={"1": dict(sight_range=2, actions={})}, legal_actions=[])
        with self.assertRaises(ValueError):
            project(state, inputs, 1)

    def test_both_units_remain_visible_on_the_same_command(self):
        state = dict(observer_group="terran", hex_radius=2, last_seen={},
                     command_hexes={"terran": [2, 0], "zerg": [-2, 0]},
                     groups=[dict(name=name, units=[dict(unit_id=uid, cell=[2, 0])])
                             for uid, name in enumerate(("terran", "zerg"), 1)])
        inputs = dict(capabilities={uid: dict(sight_range=2, actions={}) for uid in ("1", "2")},
                      legal_actions=[])
        board = encode(state, inputs, 1)
        cell = board.cells.index((2, 0))
        self.assertEqual(board.channels[cell], (0, 0, 1, 1, 1, 0))
        self.assertEqual([e.cell for e in board.entities], [cell, cell])


class TimingTest(unittest.TestCase):
    def test_arrival_and_hold_are_different_turns(self):
        from spatial_timing import features, NAMES
        scout = dict(cell=[0, 0], unit_id=1, health=1)
        enemy = dict(cell=[2, 0], unit_id=2, health=1)
        view = dict(observer_group="terran", command_hexes={"terran": [2, 0], "zerg": [-2, 0]},
                    groups=[dict(name="terran", units=[scout]), dict(name="zerg", units=[enemy])])
        move = dict(key="move_short", type="move", min_range=1, max_range=1)
        inputs = dict(capabilities={uid: dict(actions={"move_short": move}) for uid in ("1", "2")})
        order = dict(unit_id=1, action_key="move_short", end_point=[-1, 0], path=[[-1, 0]])
        values = dict(zip(NAMES, features(view, inputs, order, []), strict=True))
        self.assertEqual((values["actor_arrival"], values["actor_hold"]), (2, 3))
        self.assertEqual((values["enemy_arrival"], values["enemy_hold"]), (0, 1))

    def test_recovery_and_range_compete_for_turns(self):
        from spatial_timing import features, NAMES
        unit = dict(cell=[0, 0], unit_id=1, health=1, energy=0, max_energy=2)
        view = dict(observer_group="terran", command_hexes={"terran": [3, 0], "zerg": [-3, 0]},
                    groups=[dict(name="terran", units=[unit]), dict(name="zerg", units=[])])
        actions = dict(move=dict(type="move", min_range=1, max_range=1),
                       reload=dict(type="slow ability", energy_consumption=-1),
                       shoot=dict(type="ability", damage=1, min_range=2, max_range=2, energy_consumption=2))
        inputs = dict(capabilities={"1": dict(actions=actions)})
        order = dict(unit_id=1, action_key="reload", end_point=[0, 0], path=[])
        values = dict(zip(NAMES, features(view, inputs, order, []), strict=True))
        self.assertEqual(values["actor_ready"], 3)
        self.assertEqual(values["actor_intercept"], 4)
        self.assertEqual(values["actor_attack"], -2)
        self.assertEqual(values["enemy_arrival"], -2)
        actions["shoot"]["energy_consumption"] = 3
        self.assertEqual(dict(zip(NAMES, features(view, inputs, order, [])))["actor_ready"], -1)


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after project import")
class ReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "timing.json"
            subprocess.run([os.environ["GODOT"], "--headless", "--path", PROJECT,
                            "--log-file", path.with_suffix(".log"), "res://tests/spatial_timing.tscn",
                            "--", path], check=True, timeout=30)
            cls.data = json.loads(path.read_text())

    def test_replay_matches_live_for_every_order_in_both_seats(self):
        from spatial_timing import features, NAMES
        self.assertEqual(self.data["names"], list(NAMES))
        for case in self.data["positions"]:
            inputs = case["inputs"]
            for order, live in zip(inputs["legal_actions"], case["live"], strict=True):
                self.assertEqual(features(case["view"], inputs, order, []), live, order)

    def test_one_turn_reverses_which_target_to_shoot_first(self):
        races = self.data["races"]
        self.assertEqual([(r["winner"], r["turns"]) for r in races],
                         [("", 2), ("zerg", 1), ("", 2), ("terran", 2)])
        self.assertEqual(races[1]["reason"], "command_hex_capture")
        values = [dict(zip(self.data["names"], r["live"])) for r in races]
        self.assertEqual([v["enemy_hold"] for v in values], [1, 1, 2, 2])
        self.assertEqual([v["actor_intercept"] for v in values], [1, 2, 1, 2])

    def test_shared_command_and_same_unit_hold(self):
        draw, late, swap = self.data["holds"]
        self.assertEqual(draw["reason"], "simultaneous_command_hex_capture")
        self.assertEqual(late["reason"], "command_hex_capture")
        self.assertEqual(late["winner"], "terran")
        self.assertEqual(swap["winner"], "zerg")
        for case in (draw, late, swap):
            self.assertEqual(case["turns"], 2)
            values = dict(zip(self.data["names"], case["live"]))
            self.assertEqual((values["actor_arrival"], values["actor_hold"]), (1, 2))
        self.assertEqual([case["live"][6] for case in (draw, late, swap)], [2, 3, 2])

    def test_exhausted_excavator_can_resupply_after_one_reload(self):
        case = self.data["recovery"]
        self.assertFalse(case["before"])
        self.assertTrue(case["after"])
        values = dict(zip(self.data["names"], case["live"]))
        self.assertEqual(values["actor_ready"], 2)
        self.assertEqual(values["actor_intercept"], -1)
