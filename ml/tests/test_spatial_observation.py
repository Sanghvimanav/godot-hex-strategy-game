"""Synthetic observations from the tactical export boundary."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from ml.tests.test_tactical_training import synthetic_pair
from spatial_observation import project


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after project import")
class SpatialReplayTest(unittest.TestCase):
    def test_saved_pair_preserves_both_seats_and_unknown_enemy_command(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        godot = os.environ["GODOT"]
        synthetic_pair(folder, godot)
        game = json.loads((folder / "play.json").read_bytes())["games"][0]
        first = game["history"][0]
        for observer in ("terran", "zerg"):
            view = first["views"][observer]
            result = project(view, first["inputs"][observer], first["turn"])
            cells = result["cells"]
            self.assertEqual(len(cells), 127)
            self.assertNotIn((6, 1), cells)
            for side, command in view["command_hexes"].items():
                if side != view["observer_group"]:
                    self.assertEqual(cells[tuple(command)], "unseen")
            for group in view["groups"]:
                for unit in group["units"]:
                    self.assertEqual(cells[tuple(unit["cell"])], "occupied")
            self.assertIn("empty", cells.values())

    def test_hidden_moves_do_not_change_replayed_inputs_or_live_decisions(self):
        import subprocess
        from ml.tests.test_tactical_training import PROJECT
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = folder / "result.json"
        subprocess.run([os.environ["GODOT"], "--headless", "--path", PROJECT,
                        "--log-file", folder / "fixture.log", "res://tests/spatial_observation.tscn",
                        "--", path], check=True, timeout=15)
        cases = json.loads(path.read_text())
        for side in ("terran", "zerg"):
            a, b = cases[side]
            self.assertNotEqual(a["enemy"], b["enemy"])
            self.assertNotEqual(a["submitted"], b["submitted"])
            self.assertEqual(a["decision"], b["decision"])
            self.assertEqual(a["live"], b["live"])
            for case in (a, b):
                self.assertEqual(case["live"], case["replay"])
                view = project(**case["live"])
                self.assertEqual(list(view["sightings"].values()), [1])
                self.assertEqual(view["cells"][2, 0], "empty")
                self.assertEqual(view["cells"][3, 0], "unseen")
                self.assertIn((3, 0), next(iter(view["possible"].values())))
                fresh = project(**case["reset"])
                self.assertEqual((fresh["sightings"], fresh["possible"]), ({}, {}))


class InferenceTest(unittest.TestCase):
    def setUp(self):
        unit = dict(unit_id=1, cell=[0, 0], health=1)
        self.state = dict(observer_group="terran", hex_radius=3,
                          groups=[dict(name="terran", units=[unit]), dict(name="zerg", units=[])],
                          command_hexes={"terran": [3, 0], "zerg": [-3, 0]},
                          last_seen={"2": dict(turn=1, unit=dict(unit_id=2, cell=[1, 0]))})
        self.inputs = dict(capabilities={"1": dict(sight_range=1, actions={"move": dict(key="move")})},
                           legal_actions=[dict(unit_id=1, action_key="move", end_point=[1, 0], path=[[1, 0]])])

    def test_inference_refuses_privileged_fields_and_future_sightings(self):
        self.assertEqual(project(self.state, self.inputs, 2)["sightings"], {2: 1})
        for obj in (self.state, self.inputs, self.state["groups"][0]["units"][0],
                    self.state["last_seen"]["2"]["unit"], self.inputs["legal_actions"][0],
                    self.inputs["capabilities"]["1"]["actions"]["move"]):
            for name in ("teacher", "labels"):
                with self.subTest(name=name, obj=obj), self.assertRaises(ValueError):
                    obj[name] = 42
                    project(self.state, self.inputs, 2)
                del obj[name]
        with self.assertRaises(ValueError):
            project(self.state, self.inputs, 0)
        self.state["last_seen"]["2"]["turn"] = 3
        with self.assertRaises(ValueError):
            project(self.state, self.inputs, 2)

    def test_no_nested_teacher_data_or_hidden_unit_can_enter_observation(self):
        self.state["groups"][1]["units"].append(dict(unit_id=2, cell=[2, 0]))
        self.inputs["capabilities"]["2"] = dict(sight_range=2, actions={})
        with self.assertRaises(ValueError):
            project(self.state, self.inputs, 2)
        self.state["groups"][1]["units"][0]["cell"] = [1, 0]
        self.state["groups"][1]["units"][0]["health"] = {"teacher": 3}
        with self.assertRaises(ValueError):
            project(self.state, self.inputs, 2)
