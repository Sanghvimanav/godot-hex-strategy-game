"""Small synthetic labels and public Godot observation probes only."""
from copy import deepcopy
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
import sys
import unittest

PROJECT = Path(__file__).resolve().parents[2] / "hex-strategy-game"
sys.path.insert(0, str(PROJECT / "tools"))
from tactical_openings import opening
from tactical_reservations import reserve_openings


def pair(seed, winner="zerg", reason="elimination", turns=1):
    initial = opening(seed)["initial"]
    request = dict(seed=seed, arm="reference", cells=[u["cell"] for u in initial["groups"][0]["units"]])
    history = []
    for turn in range(1, turns+1):
        event = dict(after="board")
        for group in initial["groups"]:
            side = group["name"]
            view = dict(initial, observer_group=side, last_seen={}, turn_number=turn)
            legal = [dict(unit_id=u["unit_id"], action_key="rest", path=[], end_point=u["cell"])
                     for u in group["units"]]
            cap = dict(actions=dict(rest=dict(key="rest")), sight_range=12)
            inputs = dict(legal_actions=legal, capabilities={str(i): cap for i in range(1, 7)})
            event[side] = dict(state=view, inputs=inputs, target=legal, played=legal, simulations=1)
        history.append(event)
    outcome = dict(winner=winner, draw=not winner and reason != "turn_limit", termination_reason=reason)
    trace = dict(initial=initial, request=request, history=history, termination=reason, outcome=outcome)
    return trace, deepcopy(trace)


class ValueTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pools = {name: [opening(seed)["initial"]] for name, seed in
                 zip(("development", "diagnostic", "selection", "v22"), range(20011, 20015))}
        pools["training"] = [opening(i)["initial"] for i in range(10201, 10207)]
        cls.reservation = reserve_openings(pools, dict(rehearsal=[], calibration=[], comparison=[], reserved=[]))

    def test_godot_seed_must_be_an_exact_catalogue_integer(self):
        from phase2_data import verified
        train, held = pair(10202), pair(10201)
        for trace in train:
            trace["request"]["seed"] = 10202.0
        verified([train], [held], self.reservation)
        self.assertIs(type(train[0]["request"]["seed"]), float)
        for invalid in (True, 10202.5, 1000000.0, "10202", float("inf")):
            for trace in train:
                trace["request"]["seed"] = invalid
            with self.subTest(seed=invalid), self.assertRaises(ValueError):
                verified([train], [held], self.reservation)

    def test_only_replayed_reference_games_in_separate_training_families(self):
        from phase2_data import verified
        train, held = pair(10202), pair(10201)
        self.assertEqual(verified([train], [held], self.reservation), ([train[0]], [held[0]]))
        tampered = deepcopy(train)
        tampered[1]["outcome"]["winner"] = "terran"
        illegal = deepcopy(train)
        for trace in illegal:
            trace["history"][0]["zerg"]["played"] = []
        for invalid in (tampered, illegal, pair(10203), pair(20011), held):
            with self.assertRaises(ValueError):
                verified([invalid], [held], self.reservation)

    def test_result_scores_both_seats_and_never_guesses_a_missing_winner(self):
        from phase2_value import score
        for winner, reason, expected in [
                ("terran", "elimination", [1, 0]), ("zerg", "command_hex_capture", [0, 1]),
                ("", "simultaneous_command_hex_capture", [.5, .5]), ("", "elimination", [.5, .5]),
                ("", "turn_limit", [None, None])]:
            trace, _ = pair(10202, winner, reason)
            self.assertEqual([score(trace, side) for side in ("terran", "zerg")], expected)
            del trace["outcome"]["winner"]
            with self.assertRaises(ValueError):
                score(trace, "zerg")
        for invalid in [pair(10202, "", "command_hex_capture"), pair(10202, "terran", "turn_limit")]:
            with self.assertRaises(ValueError):
                score(invalid[0], "terran")

    def test_only_training_labels_shape_portable_prediction(self):
        from phase2_value import fit, predict
        training = pair(10202)
        checkpoint, _ = fit([training], [pair(10201)], self.reservation)
        changed, _ = fit([training], [pair(10201, "terran")], self.reservation)
        self.assertEqual(changed, checkpoint)
        for side in ("terran", "zerg"):
            seat = training[0]["history"][0][side]
            value = predict(checkpoint, seat["state"], seat["inputs"], 1)
            self.assertEqual(value > .5, side == "zerg")
            for name in ("outcome", "played", "after"):
                with self.assertRaises(ValueError):
                    predict(checkpoint, dict(seat["state"], **{name: "secret"}), seat["inputs"], 1)

    def test_report_compares_faction_prior_and_value_only_on_resolved_seats(self):
        from phase2_value import fit
        from full_game_dev import digest
        train = [pair(10202), pair(10204, "", "turn_limit", 60)]
        held = [pair(10201, "terran"), pair(10203, "", "simultaneous_command_hex_capture")]
        checkpoint, report = fit(train, held, self.reservation)
        self.assertEqual(report["checkpoint_sha256"], digest(checkpoint))
        self.assertEqual(report["train"]["caps"], 1)
        self.assertEqual(report["train"]["examples"], 2)
        self.assertEqual(report["held"]["draws"], 1)
        self.assertEqual(report["held"]["examples"], 4)
        self.assertGreater(report["seconds"], 0)
        baseline = report["baseline"]["overall"]
        self.assertEqual(baseline["mse"], .625)
        self.assertEqual(baseline["ece"], .75)
        self.assertEqual(len(baseline["bins"]), 10)
        self.assertEqual(report["baseline"]["zerg"]["mae"], .75)
        self.assertLess(report["value"]["overall"]["mse"], .625)

    @unittest.skipUnless(os.getenv("GODOT"), "requires imported Godot project")
    def test_native_prediction_matches_python_under_hidden_movement_and_changed_orders(self):
        from phase2_value import fit, predict
        checkpoint, _ = fit([pair(10202)], [pair(10201)], self.reservation)
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        weights, request, out = [folder / name for name in ("weights", "request", "out")]
        weights.write_text(json.dumps(checkpoint))
        request.write_text(json.dumps(dict(path=str(weights), sha256=hashlib.sha256(weights.read_bytes()).hexdigest())))
        subprocess.run([os.environ["GODOT"], "--headless", "--path", PROJECT,
                        "--log-file", folder / "fixture.log", "res://tests/position_value.tscn",
                        "--", request, out], timeout=20, check=True)
        result = json.loads(out.read_text())
        self.assertTrue(result["rejects_tampering"])
        self.assertEqual(result["unsupported"], -1)
        for side in ("terran", "zerg"):
            a, b = result[side]
            self.assertNotEqual(a["enemy"], b["enemy"])
            self.assertNotEqual(a["submitted"], b["submitted"])
            self.assertEqual(a["value"], b["value"])
            self.assertAlmostEqual(a["value"], predict(checkpoint, **a["live"]))
