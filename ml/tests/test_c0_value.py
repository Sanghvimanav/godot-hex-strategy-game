"""Synthetic reference pairs and a public Godot observation probe."""
import os
import unittest

from ml.tests.test_phase2_value import evidence, pair
import spatial_policy


def reference(*args, **kwargs):
    copies = pair(*args, **kwargs)
    for trace in copies:
        for event in trace["history"]:
            for side in ("terran", "zerg"):
                for cap in event[side]["inputs"]["capabilities"].values():
                    cap["actions"]["rest"]["type"] = "rest"
    return copies


def policy():
    net = spatial_policy._model(225, True)
    return dict(format=spatial_policy.FORMAT, attention=True, seed=225, epoch=1000, rows=1000, epoch_unit="optimizer_updates", optimizer="SGD",
                weights={k: v.tolist() for k, v in net.state_dict().items()})


class C0ValueTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from ml.tests.test_phase2_value import ValueTest as Fixtures
        Fixtures.setUpClass()
        cls.reservation = Fixtures.reservation

    def fit(self, train, held, source=None):
        from c0_value import fit
        return fit(train, held, self.reservation, source or policy(), evidence=evidence(train, held))

    def test_only_training_targets_shape_the_frozen_policy_readout(self):
        from c0_value import predict
        from full_game_dev import digest
        train = [reference(10202)]
        source = policy()
        pin = digest(source)
        model, _ = self.fit(train, [reference(10201)], source)
        changed, _ = self.fit(train, [reference(10201, "terran")], source)
        self.assertEqual(model, changed)
        self.assertEqual(pin, model["policy_sha256"])
        self.assertEqual(pin, digest(source))
        for side in ("terran", "zerg"):
            seat = train[0][0]["history"][0][side]
            result = predict(model, seat["state"], seat["inputs"], 1)
            self.assertEqual(result > .5, side == "zerg")
            with self.assertRaises(ValueError):
                predict(model, dict(seat["state"], played=[]), seat["inputs"], 1)

    def test_held_errors_by_game_and_turn_exclude_capped_outcomes(self):
        train = [reference(10202), reference(10204, "", "turn_limit", 60)]
        held = [reference(10201, "terran", turns=11), reference(10203, "", "turn_limit", 60)]
        model, report = self.fit(train, held)
        self.assertEqual(report["train"]["examples"], 2)
        self.assertEqual(report["held"]["examples"], 22)
        self.assertEqual(report["baseline"]["overall"]["mse"], 1)
        self.assertEqual(report["baseline"]["overall"]["ece"], 1)
        self.assertEqual(len(report["value"]["zerg"]["bins"]), 10)
        self.assertEqual(len(report["games"]), 1)
        self.assertEqual(report["games"][0]["value"], report["value"])
        self.assertEqual([stage["examples"] for stage in report["stages"].values()], [10, 10, 2])

    def test_reject_wrong_source_missing_receipts_and_corrupt_weights(self):
        from c0_value import valid, fit
        source = policy()
        train, held = [reference(10202)], [reference(10201)]
        with self.assertRaises(ValueError):
            fit(train, held, self.reservation, source)
        for changed in (dict(epoch=200), dict(seed=226), dict(optimizer="AdamW")):
            with self.assertRaises(ValueError):
                self.fit(train, held, dict(source, **changed))
        model, _ = self.fit(train, held)
        self.assertTrue(valid(model))
        self.assertFalse(valid(dict(model, policy_sha256="")))
        model["head"]["2.weight"][0][0] = float("inf")
        self.assertFalse(valid(model))

    @unittest.skipUnless(os.getenv("GODOT"), "requires an imported Godot project")
    def test_native_projection_matches_python_with_colocated_units_and_fog(self):
        from c0_value import predict
        from ml.tests.test_phase2_replies import run_scene
        model, _ = self.fit([reference(10202)], [reference(10201)])
        samples = run_scene("../tests/c0_value", model)
        self.assertEqual(len(samples), 4)
        for sample in samples:
            actual = sample.pop("prediction")
            self.assertAlmostEqual(actual, predict(model, **sample), places=6)

    def test_spatial_freezes_convolutions_and_attention(self):
        from c0_value import fit, valid, FULL
        train, held = [reference(10202)], [reference(10201)]
        source = policy()
        model, _ = fit(train, held, self.reservation, source, full=True, evidence=evidence(train, held))
        self.assertEqual(model["format"], FULL)
        for field in ("_encoder", "_weights"):
            self.assertFalse(valid(dict(model, **{field: None})))
        self.assertTrue(valid(model))
        for key in ("convs.0.weight", "convs.1.weight", "qkv.weight"):
            self.assertEqual(model["spatial"][key], source["weights"][key])
        model["spatial"]["qkv.weight"].pop()
        self.assertFalse(valid(model))

    @unittest.skipUnless(os.getenv("GODOT"), "requires an imported Godot project")
    def test_spatial_native_parity_across_fog_and_both_seats(self):
        from c0_value import fit, predict
        from ml.tests.test_phase2_replies import run_scene
        train, held = [reference(10202)], [reference(10201)]
        model, _ = fit(train, held, self.reservation, policy(), full=True, evidence=evidence(train, held))
        self.assertEqual(run_scene("../tests/c0_value", dict(model, _encoder=None)), [])
        samples = run_scene("../tests/c0_value", model)
        self.assertEqual(len(samples), 4)
        for sample in samples:
            self.assertAlmostEqual(sample.pop("prediction"), predict(model, **sample), places=6)

    def test_map_weights_real_hexes_only_and_learns_from_empty_lanes(self):
        import torch
        from c0_value import _features
        units = torch.zeros(48, dtype=torch.double)
        cells = torch.zeros((2, 14), dtype=torch.double)
        cells[1, 0] = 2
        cells[1, -1] = 1
        gate = torch.zeros(14, dtype=torch.double)
        mixed = _features([(units, cells), (units, torch.ones((4, 14), dtype=torch.double))], gate)
        self.assertEqual(mixed[0, 48], 1.)
        self.assertEqual(mixed[1, 48], 1.)
        gate[-1] = 3.
        self.assertGreater(_features([(units, cells)], gate)[0, 48], 1.9)

    @unittest.skipUnless(os.getenv("GODOT"), "requires an imported Godot project")
    def test_map_native_parity_and_gate_validation(self):
        from c0_value import fit, predict, valid
        from ml.tests.test_phase2_replies import run_scene
        train, held = [reference(10202)], [reference(10201)]
        model, _ = fit(train, held, self.reservation, policy(), full=True, mapped=True, evidence=evidence(train, held))
        self.assertTrue(valid(model))
        self.assertFalse(valid(dict(model, gate=model["gate"][:-1])))
        self.assertTrue(any(model["gate"]))
        samples = run_scene("../tests/c0_value", model)
        self.assertEqual(len(samples), 4)
        for sample in samples:
            self.assertAlmostEqual(sample.pop("prediction"), predict(model, **sample), places=6)
