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


def source_revision(path):
    return hashlib.sha256((PROJECT / path).read_bytes()).hexdigest()


def receipt_inputs(train, held):
    from full_game_dev import digest
    records = [dict(seed=t["request"]["seed"], split=name, trace_sha256=digest(t))
               for name, games in (("train", train), ("held", held)) for t, _ in games]
    index = json.dumps(dict(format="phase2_reference_pairs", revision="a"*40, pairs=records)).encode()
    receipt = dict(games=2*len(records), failed=False, checkpoint=hashlib.sha256(index).hexdigest())
    frozen = dict(code_revision="git:"+"a"*40, rules_version="a"*40, suite="phase2_generation",
                  seeds=[p["seed"] for p in records], holdout=[p["seed"] for p in records if p["split"] == "held"])
    return index, receipt, frozen


def evidence(train, held):
    from phase2_outcomes import Generation
    return Generation(*receipt_inputs(train, held))


def pair(seed, winner="zerg", reason="elimination", turns=1):
    initial = opening(seed)["initial"]
    request = dict(seed=seed, arm="reference", cells=[u["cell"] for u in initial["groups"][0]["units"]])
    history = []
    for turn in range(1, turns+1):
        event = dict(after="b"*64)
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
    trace.update(format="tactical_generation_v2", game_id=f"reference:{seed}", turns=turns,
                 generator_sha256=source_revision("tools/phase1_generation.gd"),
                 rules_sha256=source_revision("src/simulation/pure_state_command_hex_rules.gd"),
                 final_sha256=history[-1]["after"])
    return trace, deepcopy(trace)


class ValueTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pools = {name: [opening(seed)["initial"]] for name, seed in
                 zip(("development", "diagnostic", "selection", "v22"), range(20011, 20015))}
        pools["training"] = [opening(i)["initial"] for i in range(10201, 10207)]
        cls.reservation = reserve_openings(pools, dict(rehearsal=[], calibration=[], comparison=[], reserved=[]))

    def fit(self, train, held):
        from phase2_value import fit
        return fit(train, held, self.reservation, evidence=evidence(train, held))

    def test_fit_requires_replay_evidence_even_if_both_copies_agree(self):
        from phase2_value import fit
        train, held = [pair(10202)], [pair(10201)]
        pins = evidence(train, held)
        with self.assertRaises(ValueError):
            fit(train, held, self.reservation)
        for copy in train[0]:
            copy["outcome"]["winner"] = "terran"
        with self.assertRaises(ValueError):
            fit(train, held, self.reservation, evidence=pins)

    def test_unsettled_or_incomplete_generation_cannot_supply_targets(self):
        from phase2_outcomes import Generation
        index, receipt, frozen = receipt_inputs([pair(10202)], [pair(10201)])
        for bad in (dict(receipt, games=2), dict(receipt, failed=True), dict(receipt, checkpoint="0"*64)):
            with self.assertRaises(ValueError):
                Generation(index, bad, frozen)
        for bad in (dict(frozen, holdout=[10202]), dict(frozen, rules_version="d"*40),
                    dict(frozen, suite="evaluation")):
            with self.assertRaises(ValueError):
                Generation(index, receipt, bad)

    def test_wrong_split_cannot_supply_targets(self):
        from phase2_data import verified
        train, held = [pair(10202)], [pair(10201)]
        with self.assertRaises(ValueError):
            verified(train, held, self.reservation, evidence=evidence(held, train))

    def test_corrupt_terminal_evidence_is_rejected_before_any_labels(self):
        from phase2_data import verified
        train, held = [pair(10202)], [pair(10201)]
        for field, value in (("turns", 0), ("format", "unknown"), ("game_id", "reference:1"),
                             ("generator_sha256", "0"*64), ("rules_sha256", "0"*64),
                             ("final_sha256", "f"*64), ("outcome", {}), ("outcome", None),
                             ("termination", "unknown"), ("outcome", dict(winner="zerg", draw=True,
                                                                         termination_reason="elimination"))):
            broken = deepcopy(train)
            for copy in broken[0]:
                copy[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                verified(broken, held, self.reservation, evidence=evidence(broken, held))

    def test_godot_seed_must_be_an_exact_catalogue_integer(self):
        from phase2_data import verified
        train, held = pair(10202), pair(10201)
        for trace in train:
            trace["request"]["seed"] = 10202.0
        verified([train], [held], self.reservation, evidence=evidence([train], [held]))
        self.assertIs(type(train[0]["request"]["seed"]), float)
        for invalid in (True, 10202.5, 1000000.0, "10202", float("inf")):
            for trace in train:
                trace["request"]["seed"] = invalid
            with self.subTest(seed=invalid), self.assertRaises(ValueError):
                verified([train], [held], self.reservation, evidence=evidence([train], [held]))

    def test_only_replayed_reference_games_in_separate_training_families(self):
        from phase2_data import verified
        train, held = pair(10202), pair(10201)
        actual = verified([train], [held], self.reservation, evidence=evidence([train], [held]))
        self.assertEqual(actual, ([train[0]], [held[0]]))
        tampered = deepcopy(train)
        tampered[1]["outcome"]["winner"] = "terran"
        illegal = deepcopy(train)
        for trace in illegal:
            trace["history"][0]["zerg"]["played"] = []
        for invalid in (tampered, illegal, pair(10203), pair(20011), held):
            with self.assertRaises(ValueError):
                verified([invalid], [held], self.reservation, evidence=evidence([invalid], [held]))

    def test_result_scores_both_seats_and_never_guesses_a_missing_winner(self):
        from phase2_value import score
        for winner, reason, expected in [
                ("terran", "elimination", [1, 0]), ("zerg", "elimination", [0, 1]),
                ("terran", "command_hex_capture", [1, 0]), ("zerg", "command_hex_capture", [0, 1]),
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
        from phase2_value import predict
        training = pair(10202)
        checkpoint, _ = self.fit([training], [pair(10201)])
        changed, _ = self.fit([training], [pair(10201, "terran")])
        self.assertEqual(changed, checkpoint)
        for side in ("terran", "zerg"):
            seat = training[0]["history"][0][side]
            value = predict(checkpoint, seat["state"], seat["inputs"], 1)
            self.assertEqual(value > .5, side == "zerg")
            for name in ("outcome", "played", "after"):
                with self.assertRaises(ValueError):
                    predict(checkpoint, dict(seat["state"], **{name: "secret"}), seat["inputs"], 1)

    def test_report_compares_faction_prior_and_value_only_on_resolved_seats(self):
        from full_game_dev import digest
        train = [pair(10202), pair(10204, "", "turn_limit", 60)]
        held = [pair(10201, "terran"), pair(10203, "", "simultaneous_command_hex_capture")]
        checkpoint, report = self.fit(train, held)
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
        from phase2_value import predict
        checkpoint, _ = self.fit([pair(10202)], [pair(10201)])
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
