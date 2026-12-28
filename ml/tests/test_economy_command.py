"""Public economy Command checks. No approvals, claims or live openings."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))
import economy_transfer as transfer


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT for synthetic pair")
class CommandTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.adapter = transfer.TransferSuite(command=True)

    def test_mirrored_seats_observe_opposite_commands_through_replay(self):
        self.assertEqual(self.adapter.inspect(), dict(benchmark="decisive_full_game", arena_suite_version=2,
                                                     map_profile="economy_command_v1"))
        manifest, traces = self.adapter.rehearse(self.folder, multi_turn=True)
        self.assertEqual(manifest["map_profile"], "public_command_rehearsal")
        self.assertEqual([game["challenger_group"] for game in manifest["games"]], ["terran", "zerg"])
        self.assertEqual(manifest["counts"], {"unresolved": 2})
        for trace in traces:
            self.assertEqual(len(trace["history"]), 3)
            for turn in trace["history"]:
                self.assertEqual(turn["command_hex_capture_completed"], {"terran": False, "zerg": False})
                for state in [turn["state_before"], turn["state_after"], *turn["views"].values()]:
                    self.assertEqual(state["command_hexes"], {"terran": [6, 0], "zerg": [-6, 0]})
        self.assertEqual(self.adapter.replay_saved(self.folder, public=True), (manifest, traces))

    def test_complete_hold_before_cap(self):
        check = subprocess.run([os.environ["GODOT"], "--headless", "--log-file", str(self.folder / "holds.log"),
                                "--path", str(transfer.PROJECT), "res://tests/economy_command_holds.tscn"],
                               capture_output=True, text=True, timeout=15)
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
        self.assertNotIn("SCRIPT ERROR:", check.stdout + check.stderr)

    def test_replay_rejects_tampered_objectives_and_outcomes(self):
        self.adapter.rehearse(self.folder)
        path = self.folder / "rehearse.json"
        saved = path.read_bytes()
        with self.assertRaises(ValueError):
            transfer.TransferSuite().replay_saved(self.folder, public=True)
        for field in ("initial", "view", "capture", "outcome", "seats", "missing"):
            with self.subTest(field=field):
                packet = json.loads(saved)
                game = packet["games"][1]
                row = game["history"][0]
                if field == "initial":
                    packet["initial"]["command_hexes"]["zerg"] = [-6, 6]
                elif field == "view":
                    del row["views"]["terran"]["command_hexes"]
                elif field == "capture":
                    row["command_hex_capture_completed"]["terran"] = True
                elif field == "outcome":
                    game.update(status="terminal", winner_group="zerg", termination_reason="command_hex_capture")
                elif field == "seats":
                    packet["games"].reverse()
                else:
                    game.clear()
                path.write_text(json.dumps(packet))
                with self.assertRaises(ValueError):
                    self.adapter.replay_saved(self.folder, public=True)
