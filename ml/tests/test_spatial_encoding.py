"""C0 encoding of synthetic GameplayAI observations."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from ml.tests.test_tactical_training import PROJECT
from spatial_encoding import encode


class BoardTest(unittest.TestCase):
    def setUp(self):
        self.unit = dict(unit_id=7, cell=[0, 0], health=3, energy=2)
        self.state = dict(observer_group="terran", hex_radius=6,
                          groups=[dict(name="zerg", units=[]), dict(name="terran", units=[self.unit])],
                          command_hexes=dict(terran=[6, 0], zerg=[-6, 0]), last_seen={})
        self.inputs = dict(capabilities={"7": dict(sight_range=2, actions={})}, legal_actions=[])

    def test_board_distinguishes_fog_empty_occupancy_and_missing_neighbors(self):
        board = encode(self.state, self.inputs, 1)
        self.assertEqual(len(board.cells), 127)
        index = board.cells.index
        self.assertEqual(board.channels[index((0, 0))], (0, 0, 1, 0, 0, 0))
        self.assertEqual(board.channels[index((2, 0))], (0, 1, 0, 0, 0, 0))
        self.assertEqual(board.channels[index((-6, 0))], (1, 0, 0, 0, 0, 1))
        self.assertEqual(board.channels[index((6, 0))], (1, 0, 0, 0, 1, 0))
        self.assertEqual(board.neighbors[index((6, 0))],
                         (-1, -1, index((6, -1)), index((5, 0)), index((5, 1)), -1))
        self.assertEqual(sum(i >= 0 for row in board.neighbors for i in row), 684)

    def test_irregular_mask_preserves_visible_units_and_individual_mechanics(self):
        self.state["groups"][0]["units"] = [dict(unit_id=8, cell=[1, 0], health=4)]
        self.unit["effects"] = [dict(kind="stun", duration=1, pending_first_tick=True)]
        shot = dict(key="shot", type="fast ability", damage=1, max_range=2, energy_consumption=2)
        self.inputs["capabilities"]["7"]["actions"]["shot"] = shot
        self.inputs["capabilities"]["8"] = dict(sight_range=1, actions={"shot": shot.copy()})
        self.inputs["legal_actions"].append(dict(unit_id=7, action_key="shot", end_point=[1, 0], path=[]))
        mask = {(0, 0), (1, 0), (6, 0), (-6, 0)}
        board = encode(self.state, self.inputs, 1, mask=mask)
        self.assertEqual(board.neighbors[1], (2, -1, -1, -1, -1, -1))
        self.assertEqual(board.channels[2], (0, 0, 0, 1, 0, 0))
        own, enemy = board.entities
        self.assertEqual((own.cell, enemy.cell), (1, 2))
        self.assertEqual(own.condition, dict(health=3, energy=2, effects=self.unit["effects"]))
        self.assertEqual(board.options[0].mechanics, dict(type="fast ability", damage=1,
                                                         max_range=2, energy_consumption=2))
        shot["damage"] = 3
        changed = encode(self.state, self.inputs, 1, mask=mask)
        self.assertEqual(changed.options[0].mechanics["damage"], 3)
        self.assertEqual(changed.entities[1], enemy)
        self.assertNotEqual(changed.entities[0], own)
        with self.assertRaises(ValueError):
            encode(self.state, self.inputs, 1, mask=mask - {(1, 0)})

    def test_coordinate_changes_preserve_ordered_paths_and_directional_effects(self):
        self.inputs["capabilities"]["7"]["actions"] = {
            "dash": dict(key="dash", type="move", max_range=2),
            "strike": dict(key="strike", type="ability", damage=1,
                           area_of_effect=dict(directions=[2], distance=1))}
        actions = self.inputs["legal_actions"]
        actions.extend([dict(unit_id=7, action_key="dash", end_point=[1, 1], path=[[1, 0], [1, 1]]),
                        dict(unit_id=7, action_key="strike", end_point=[1, 0], path=[])])
        for reflected, endpoint, splash, direction in [
                (False, (2, -1), (0, -1), 2), (True, (1, -2), (1, 0), 4)]:
            board = encode(self.state, self.inputs, 1, rotation=1, reflected=reflected)
            move, attack = board.options
            self.assertEqual([board.cells[i] for i in move.path], [(1, -1), endpoint])
            self.assertEqual(board.cells[move.target], endpoint)
            self.assertEqual(board.cells[attack.target], (1, -1))
            self.assertEqual(attack.mechanics["area_of_effect"]["directions"], [direction])
            self.assertEqual([board.cells[i] for i in attack.area], [splash])
            self.assertEqual([board.order(i) for i in (1, 0)], actions[::-1])


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after project import")
class ReplayTest(unittest.TestCase):
    def test_hidden_routes_preserve_both_seats_live_and_replayed_boards(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = folder / "cases.json"
        subprocess.run([os.environ["GODOT"], "--headless", "--path", PROJECT,
                        "--log-file", folder / "fixture.log", "res://tests/spatial_observation.tscn",
                        "--", path], check=True, timeout=15)
        cases = json.loads(path.read_text())
        for side in ("terran", "zerg"):
            a, b = cases[side]
            for rotation in range(6):
                for reflected in (True, False):
                    frame = dict(rotation=rotation, reflected=reflected)
                    board = encode(**a["live"], **frame)
                    self.assertEqual(board, encode(**a["replay"], **frame))
                    self.assertEqual(board, encode(**b["live"], **frame))
                    self.assertEqual([u.own for u in board.entities], [True])
                    self.assertEqual([board.order(i) for i in range(len(board.options))],
                                     a["live"]["inputs"]["legal_actions"])
                    home = a["live"]["state"]["command_hexes"][side]
                    if not rotation and not reflected:
                        self.assertEqual(board.channels[board.cells.index(tuple(home))][4], 1)
