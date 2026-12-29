"""Synthetic tactical games only."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))
from economy_transfer import _geometry
from tactical_six import DEPLOYMENTS, _initial
from tactical_openings import opening, reserve


class OpeningTest(unittest.TestCase):
    def test_generated_families_are_disjoint_even_after_symmetry_and_seat_swaps(self):
        training = list(range(10001, 11624))
        validation = list(range(20001, 20718))
        cases = reserve(training, validation)
        self.assertEqual([c["seed"] for c in cases], training + validation)
        families = {"training": set(), "validation": set()}
        seen = {_geometry(_initial(seed)) for seed in DEPLOYMENTS}
        for case in cases:
            self.assertEqual(case, opening(case["seed"]))
            families[case["pool"]].add(case["family"])
            state = case["initial"]
            self.assertNotIn(_geometry(state), seen)
            seen.add(_geometry(state))
            self.assertEqual(state["command_hexes"], {"terran": [6, 0], "zerg": [-6, 0]})
            self.assertFalse(state["tile_resources"])
            cells = [unit["cell"] for group in state["groups"] for unit in group["units"]]
            self.assertEqual(cells[3:], [[-q, -r] for q, r in cells[:3]])
            self.assertEqual(len(set(map(tuple, cells))), 6)
        self.assertTrue(families["training"].isdisjoint(families["validation"]))
        self.assertTrue(all(len(names) >= 2 for names in families.values()))
        for train, valid in [([10001], [10002]), ([20001], []), ([10001, 10001], []),
                             ([1], []), ([True], []), ([10001.0], []), ([], [99999])]:
            with self.assertRaises(ValueError):
                reserve(train, valid)


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT for saved-order replay")
class PairedReplayTest(unittest.TestCase):
    def test_replay_regenerates_both_seats_without_training_on_public_games(self):
        from tactical_openings import TacticalPairs
        suite = TacticalPairs()
        godot = os.environ["GODOT"]
        for seed in (10001, 20001):
            with self.subTest(seed=seed), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                manifest, traces = suite.rehearse(folder, godot, seed)
                self.assertEqual(manifest["map_profile"], "tactical_generated_fixture")
                self.assertEqual([g["challenger_group"] for g in manifest["games"]], ["terran", "zerg"])
                for trace in traces:
                    turn, = trace["history"]
                    self.assertEqual(turn["state_before"], opening(seed)["initial"])
                    self.assertGreaterEqual(turn["simulation_usec"], 0)
                    for view in [turn["state_after"], *turn["views"].values()]:
                        self.assertFalse(view.get("tile_resources"))
                        self.assertTrue(all(not g.get("resources") for g in view["groups"]))
                with (folder / "audit.log").open("w") as log:
                    self.assertEqual(suite.replay_saved(folder, godot, "fixture", 30, log, fixture=True),
                                     (manifest, traces))

    def test_replay_rejects_contamination_and_illegal_return_orders(self):
        from tactical_openings import TacticalPairs
        suite = TacticalPairs()
        godot = os.environ["GODOT"]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            suite.rehearse(folder, godot, 10002)
            path = folder / "rehearse.json"
            saved = path.read_bytes()
            with (folder / "audit.log").open("w") as log:
                for change in ("seed", "family", "public", "tile", "store", "building", "spawn",
                               "observation", "result", "seat"):
                    with self.subTest(change=change):
                        pair = json.loads(saved)
                        start = pair["initial"]
                        game = pair["games"][1]
                        turn = game["history"][0]
                        if change == "seed":
                            del pair["seed"]
                        elif change == "family":
                            pair["family"] = opening(20001)["family"]
                        elif change == "public":
                            pair["initial"] = _initial(2)
                        elif change == "tile":
                            start["tile_resources"]["0,0"] = {"resource_type": "crystal", "amount": 10}
                        elif change == "store":
                            start["groups"][1]["resources"]["people"] = 4
                        elif change == "building":
                            start["groups"][0]["units"][0]["def_path"] = "res://src/unit/definitions/terran_base.tres"
                        elif change == "spawn":
                            turn["terran_actions"][0]["action_key"] = "spawn_scout"
                        elif change == "observation":
                            turn["views"]["zerg"]["groups"] = []
                        elif change == "result":
                            game.update(status="terminal", winner_group="terran", termination_reason="elimination")
                        else:
                            pair["games"].reverse()
                        path.write_text(json.dumps(pair))
                        with self.assertRaises(ValueError):
                            suite.replay_saved(folder, godot, "fixture", 30, log, fixture=True)
