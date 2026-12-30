"""Public one-turn fixtures only. No benchmark dispatch."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))
from economy_transfer import _geometry


class ReplayTransportTest(unittest.TestCase):
    def test_replay_preserves_godot_score_tokens(self):
        from tactical_six import TacticalSuite
        suite = TacticalSuite()
        pair = dict(suite=suite.fixture_identity, cap=1, **suite._case(1), roster=suite._roster())
        raw = json.dumps(pair)[:-1] + ',"games":[{"score":-0.0000234567891234567}]}'

        def inspect(command, **kwargs):
            request = Path(command[-2]).read_text()
            self.assertEqual(json.loads(request)["record"], json.loads(raw))
            self.assertIn(raw, request)
            raise TimeoutError("stop before game verification")

        with tempfile.TemporaryDirectory() as temp, patch("subprocess.run", side_effect=inspect):
            folder = Path(temp)
            (folder / "rehearse.json").write_text(raw)
            with self.assertRaisesRegex(TimeoutError, "stop before game verification"):
                suite.replay_saved(folder, "godot", "fixture", 30, sys.stdout, fixture=True)


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT for tactical fixtures")
class TacticalTest(unittest.TestCase):
    def setUp(self):
        from tactical_six import TacticalSuite
        self.suite = TacticalSuite()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def test_six_distinct_resource_free_command_pairs(self):
        geometries = set()
        for seed in range(1, 7):
            with self.subTest(seed=seed):
                folder = self.folder / str(seed)
                folder.mkdir()
                manifest, traces = self.suite.rehearse(folder, os.environ["GODOT"], seed)
                self.assertEqual(manifest["map_profile"], "tactical_six_fixture")
                self.assertEqual([g["challenger_group"] for g in manifest["games"]], ["terran", "zerg"])
                self.assertEqual([len(t["history"]) for t in traces], [1, 1])
                start = traces[0]["history"][0]["state_before"]
                self.assertEqual(start, traces[1]["history"][0]["state_before"])
                self.assertEqual(start["hex_radius"], 6)
                geometries.add(_geometry(start))
                units = [u for group in start["groups"] for u in group["units"]]
                self.assertEqual([Path(u["def_path"]).stem for u in units],
                                 ["marine", "scout", "excavator", "zergling", "hydralisk", "shardling"])
                cells = [tuple(u["cell"]) for u in units]
                self.assertEqual(len(set(cells)), 6)
                self.assertEqual(cells[3:], [(-x, -y) for x, y in cells[:3]])
                for x, y in cells:
                    self.assertLess(max(abs(x), abs(y), abs(x+y)), 6)
                for trace in traces:
                    turn = trace["history"][0]
                    for world in [start, turn["state_after"], *turn["views"].values()]:
                        self.assertEqual(world["command_hexes"], {"terran": [6, 0], "zerg": [-6, 0]})
                        self.assertFalse(world.get("tile_resources"))
                        for group in world["groups"]:
                            self.assertFalse(group.get("resources"))
        self.assertEqual(len(geometries), 6)

    def test_saved_replay_checks_both_seats_and_keeps_fixtures_separate(self):
        godot = os.environ["GODOT"]
        expected = self.suite.rehearse(self.folder, godot, 1)
        path = self.folder / "rehearse.json"
        original = path.read_bytes()
        with (self.folder / "audit.log").open("w") as log:
            args = (self.folder, godot, "fixture", 30, log)
            self.assertEqual(self.suite.replay_saved(*args, fixture=True), expected)
            partial = (self.folder / "rehearse.json.first-game").read_bytes()
            self.assertEqual(json.loads(partial)["games"], json.loads(original)["games"][:1])
            path.write_bytes(partial)
            with self.assertRaises(ValueError):
                self.suite.replay_saved(*args, fixture=True)
            (self.folder / "play.json").write_bytes(original)
            with self.assertRaises(ValueError):
                self.suite.replay_saved(*args)
            for change in ("resource", "seat", "command", "late", "outcome", "formation"):
                with self.subTest(change=change):
                    pair = json.loads(original)
                    game = pair["games"][1]
                    turn = game["history"][0]
                    if change == "resource":
                        pair["initial"]["groups"][1]["resources"]["crystal"] = 3
                    elif change == "seat":
                        pair["games"].reverse()
                    elif change == "command":
                        turn["views"]["terran"]["command_hexes"]["terran"] = [0, 6]
                    elif change == "late":
                        turn["decision_times_ms"]["zerg"] = 5001
                    elif change == "outcome":
                        game.update(status="terminal", winner_group="zerg")
                    else:
                        pair["seed"] = 7
                    path.write_text(json.dumps(pair))
                    with self.assertRaises(ValueError):
                        self.suite.replay_saved(*args, fixture=True)

    def test_full_pair_rejects_unknown_formations_before_dispatch(self):
        with (self.folder / "process.log").open("w") as log:
            for seed in (False, True, 0, 7, "1", 1.0):
                with self.subTest(seed=seed), self.assertRaises(ValueError):
                    self.suite.play_pair(self.folder, os.environ["GODOT"], "fixture", seed, 30, log)
        self.assertFalse((self.folder / "play-request.json").exists())
