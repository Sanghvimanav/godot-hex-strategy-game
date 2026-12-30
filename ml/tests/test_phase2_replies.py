"""Public one-turn rehearsal of the private reply diagnostic."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[2] / "hex-strategy-game"
sys.path.insert(0, str(PROJECT / "tools"))


def run_scene(name, data):
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "input"
        output = Path(folder) / "output"
        source.write_text(json.dumps(data))
        result = subprocess.run([os.environ["GODOT"], "--headless", "--log-file", Path(folder) / "log", "--path", PROJECT,
                                 f"res://tools/{name}.tscn", "--", source, output],
                                timeout=15, capture_output=True, text=True)
        if result.returncode or "SCRIPT ERROR" in result.stderr:
            raise AssertionError(result.stderr[:1500])
        return json.loads(output.read_text())


@unittest.skipUnless(os.getenv("GODOT"), "needs imported Godot project")
class ReplyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        event, = run_scene("phase1_generation", dict(arm="reference", fixture=True))["history"]
        cls.event = {side: {key: event[side][key] for key in ("state", "played")}
                     for side in ("terran", "zerg")}
        cls.legal = event["zerg"]["inputs"]["legal_actions"]

    def test_predictions_ignore_hidden_enemy_and_submitted_orders(self):
        altered = copy.deepcopy(self.event)
        enemy = altered["zerg"]
        enemy["played"] = [next(a for a in self.legal if a["unit_id"] == order["unit_id"]
                                and a != order) for order in enemy["played"]]
        enemy["state"]["groups"][1]["units"][1]["health"] = 1
        result = run_scene("phase2_replies", dict(train=[self.event], held=[self.event, altered]))
        self.assertTrue(result["model"])
        first, _, second, _ = result["decisions"]
        self.assertTrue(first["learned"]["replies"])
        self.assertEqual(first["learned"]["replies"], second["learned"]["replies"])
        self.assertEqual(first["learned"]["actions"], second["learned"]["actions"])

    def test_likelihood_and_coverage_for_a_single_visible_enemy(self):
        result = run_scene("phase2_replies", dict(train=[self.event], held=[self.event]))
        bucket = result["report"]["terran"]["partial"]
        self.assertEqual(bucket["visible_orders"], 1)
        self.assertEqual(bucket["hidden_orders"], 2)
        self.assertEqual(bucket["handwritten"]["covered"], 0)
        self.assertEqual(bucket["learned"]["covered"], 1)
        self.assertEqual(bucket["learned"]["joint_hits"], 0)
        # Zergling's actual fast move is one of two modeled replies.
        import math
        menu = sum(a["unit_id"] == 4 for a in self.legal)
        self.assertAlmostEqual(bucket["handwritten"]["mean_nll"], -math.log(.1/(menu+1)), places=4)
        self.assertAlmostEqual(bucket["learned"]["mean_nll"], -math.log(.45+.1/(menu+1)), places=4)

    def test_unseen_command_hold_is_charged_after_both_decisions(self):
        held = copy.deepcopy(self.event)
        enemy = held["zerg"]
        home = enemy["state"]["command_hexes"]["terran"]
        enemy["state"]["groups"][1]["units"][1]["cell"] = home
        enemy["played"][1] = dict(unit_id=5, action_key="reload", end_point=home, path=[])
        result = run_scene("phase2_replies", dict(train=[self.event], held=[held]))
        bucket = result["report"]["terran"]["partial"]
        self.assertEqual(bucket["changed_choices"], 1)
        self.assertEqual(bucket["changed_replies"], 1)
        for arm in ("handwritten", "learned"):
            stats = bucket[arm]
            self.assertEqual(stats["missed_danger"], 1)
            self.assertEqual(stats["losses"], 1)
            self.assertGreater(stats["usec"], 0)
            self.assertLess(stats["usec"], 5_000_000)
            self.assertTrue(1 <= stats["simulations"] <= 4)
            self.assertEqual(stats["audits"], 1)

    def test_fog_without_visible_orders_retains_joint_misses(self):
        held = copy.deepcopy(self.event)
        held["terran"]["state"]["groups"][1]["units"] = []
        held["terran"]["state"]["last_seen"] = {}
        result = run_scene("phase2_replies", dict(train=[self.event], held=[held]))
        bucket = result["report"]["terran"]["none"]
        self.assertEqual(bucket["hidden_orders"], 3)
        self.assertEqual(bucket["decisions"], 1)
        for arm in ("handwritten", "learned"):
            self.assertIsNone(bucket[arm]["mean_nll"])
            self.assertEqual(bucket[arm]["joint_hits"], 0)


class PrepareTest(unittest.TestCase):
    def test_invalid_replay_fails_before_fit(self):
        from phase2_replies import prepare
        from ml.tests.test_phase2_value import evidence, pair
        from tactical_openings import opening
        from tactical_reservations import reserve_openings
        pools = {name: [opening(seed)["initial"]] for name, seed in
                 zip(("development", "diagnostic", "selection", "v22"), range(20011, 20015))}
        pools["training"] = [opening(i)["initial"] for i in (10201, 10202)]
        reservation = reserve_openings(pools, dict(rehearsal=[], calibration=[], comparison=[], reserved=[]))
        train, held = pair(10202), pair(10201)
        request = prepare([train], [held], reservation, evidence=evidence([train], [held]))
        row, = request["train"]
        self.assertEqual(set(row["terran"]), {"state", "played"})
        train[1]["history"][0]["terran"]["played"] = []
        with self.assertRaises(ValueError):
            prepare([train], [held], reservation, evidence=evidence([train], [held]))
