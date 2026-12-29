"""One synthetic turn per faction. No validation dispatch."""
import hashlib
import json
import os
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after import")
class ComparisonTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.folder = self.root / "pair"
        self.godot = os.environ["GODOT"]
        path = self.root / "synthetic.json"
        path.write_text(json.dumps(dict(format="tactical_orders_v1", weights=[0.0]*19,
            source_id="fixture", datasets={"fixture": {}}, plan_sha256="f"*64,
            epoch=1, rows=4, parent=None, ancestry=[])))
        self.checkpoint = dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())

    def test_same_observation_control_and_live_orders_replay_for_both_factions(self):
        import proposal_comparison as comparison
        plan, attempt = comparison.rehearse(self.folder, self.godot, self.checkpoint)
        pair = json.loads((self.folder / "rehearse.json").read_bytes())
        for game, side in zip(pair["games"], ["terran", "zerg"], strict=True):
            self.assertEqual(game["challenger_group"], side)
            turn, = game["history"]
            self.assertEqual(turn["learned"]["sha256"], self.checkpoint["sha256"])
            self.assertIn(turn["learned"]["actions"], [p["actions"] for p in turn["proposals"][side]["plans"]])
            self.assertIn(turn["control"]["actions"], turn["control"]["candidates"])
            for faction, work in turn["work"].items():
                self.assertEqual(work["effective_settings"].get("proposal_checkpoint"),
                                 self.checkpoint if faction == side else None)
                self.assertLessEqual(turn["decision_times_ms"][faction], 5000)
        self.assertEqual(comparison.verify_pair(plan, self.folder, self.godot, 30), attempt)

    def test_no_dispatch_without_admission_time_and_fresh_validation_openings(self):
        import proposal_comparison as comparison
        with self.assertRaises(PermissionError):
            comparison.run_pair({}, 20301, self.folder, self.godot, 5)
        for seeds in ([20001], [20201], [10001], [20301, 20301]):
            with self.assertRaises(ValueError):
                comparison.preflight(self.godot, seeds, 30, self.checkpoint)
        with self.assertRaises(ValueError):
            comparison.run_pair(dict(seconds_cap=30, seeds=[20301]), 20301,
                                self.folder, self.godot, 0, authorized=True)
        self.assertFalse(self.folder.exists())

    def test_receipt_reports_decisions_and_caps_but_rejects_changed_orders(self):
        import proposal_comparison as comparison
        plan, _ = comparison.rehearse(self.folder, self.godot, self.checkpoint)
        report = comparison.report(plan, [self.folder])
        self.assertEqual(report["learned"]["overall"]["caps"], 2)
        self.assertEqual(report["paired_decisions"], 2)
        self.assertEqual(report["timing"]["control"]["decisions"], 2)
        self.assertEqual(report["timing"]["matched_control"]["decisions"], 2)
        self.assertGreater(report["timing"]["matched_control"]["total_ms"], 0)
        self.assertEqual(report["verdict"], "inconclusive")
        path = self.folder / "rehearse.json"
        pair = json.loads(path.read_bytes())
        pair["games"][0]["history"][0]["control"]["actions"] = []
        path.write_text(json.dumps(pair))
        with self.assertRaisesRegex(ValueError, "changed"):
            comparison.report(plan, [self.folder])
        receipt = self.folder / "attempt.json"
        forged = json.loads(receipt.read_bytes())
        forged["source_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        receipt.write_text(json.dumps(forged))
        with self.assertRaisesRegex(ValueError, "recheck"):
            comparison.verify_pair(plan, self.folder, self.godot, 30)

    def test_identical_team_in_reverse_order_does_not_displace_an_alternative(self):
        from tactical_six import initial_from_cells
        path = Path(self.checkpoint["path"])
        model = json.loads(path.read_bytes())
        model["weights"][10] = 1.0  # advance straight toward the opposing Command
        path.write_text(json.dumps(model))
        source = self.root / "opening.json"
        source.write_text(json.dumps(dict(initial=initial_from_cells([(1, 0), (3, 0), (5, 0)]))))
        result = self.root / "orders.json"
        project = Path(__file__).resolve().parents[2] / "hex-strategy-game"
        subprocess.run([self.godot, "--headless", "--log-file", self.root / "fixture.log",
                        "--path", project, "res://tests/proposal_arena.tscn", "--", source, result,
                        path, hashlib.sha256(path.read_bytes()).hexdigest(), "reverse"], check=True, timeout=30)
        seat = json.loads(result.read_bytes())["terran"]
        orders = seat["proposal"]["actions"]
        self.assertIn(list(reversed(orders)), seat["candidates"])
        self.assertFalse(seat["proposal"]["replaced"])
