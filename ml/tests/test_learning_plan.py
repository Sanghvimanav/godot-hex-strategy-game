"""Offline C0 planning with synthetic artifact identities."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"
sys.path.insert(0, str(TOOLS))

import learning_plan as plans

REQUEST = dict(model="C0", dataset="E04-B", teacher="Sentinel-4x4",
               decisions=1000, held=44, data_sha256="a"*64, split_sha256="b"*64,
               revision="c"*40)


class LearningPlans(unittest.TestCase):
    def test_inherit_c0_and_pair_every_seed_with_its_play_control(self):
        plan = plans.resolve(REQUEST)
        self.assertEqual(plan["version"], "c0-v1")
        self.assertEqual(plan["source"]["steps"], "recommended:c0-v1")
        self.assertEqual(plan["settings"], dict(optimizer="SGD", rate=.1, steps=1000,
                         batch_size=16, distinct=True, rotate=False, demonstrations=False,
                         sampler_seed=225, seeds=[225, 226, 227, 228, 229]))
        self.assertEqual(plans.c0_fits(plan), [
            dict(seed=i, sampler_seed=225, optimizer="SGD", rate=.1, steps=1000,
                 rotate=False, demos=(), checkpoints=(200, 1000), scaling=True)
            for i in range(225, 230)])

    def test_pin_wins_over_new_recommendation_then_experiment_overrides_rate(self):
        with tempfile.TemporaryDirectory() as root:
            registry = Path(root) / "registry.json"
            catalog = json.loads(plans.REGISTRY.read_text())
            old = catalog["recipes"]["c0-v1"]
            catalog["recipes"]["c0-v2"] = dict(old, settings=dict(old["settings"], steps=500))
            catalog["recommended"]["C0"] = "c0-v2"
            registry.write_text(json.dumps(catalog))
            self.assertEqual(plans.resolve(REQUEST, registry=registry)["settings"]["steps"], 500)
            pin = plans.resolve(REQUEST, version="c0-v1", overrides={"rate": .03}, registry=registry)
            self.assertEqual(pin["source"]["steps"], "pinned:c0-v1")
            self.assertEqual(pin["source"]["rate"], "override")
            self.assertEqual(plans.c0_fits(pin)[0]["rate"], .03)
            self.assertEqual(plans.c0_fits(pin)[0]["checkpoints"], (200, 1000))

    def test_fail_before_work_on_incompatible_or_ambiguous_inputs(self):
        for change in ({"model": "L01"}, {"dataset": "evaluation"}, {"teacher": "timed"},
                       {"held": 0}, {"decisions": 178}, {"revision": "HEAD"},
                       {"data_sha256": ""}, {"split_sha256": None}, {"steps": 500}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                plans.resolve(REQUEST | change)
        for change in ({"steps": True}, {"steps": 199}, {"rate": float("nan")},
                       {"rate": 0}, {"optimizer": "adam"}, {"seeds": [1, 1]},
                       {"sampler_seed": -1}, {"rotate": True}, {"batch_size": 8},
                       {"control_steps": 500}, {"demonstrations": True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                plans.resolve(REQUEST, overrides=change)
        with self.assertRaises(ValueError):
            plans.resolve(REQUEST, version="missing")
        with tempfile.TemporaryDirectory() as root:
            registry = Path(root) / "registry.json"
            registry.write_text(plans.REGISTRY.read_text().replace('"steps": 1000',
                                                                   '"steps": 500, "steps": 1000'))
            with self.assertRaises(ValueError):
                plans.resolve(REQUEST, registry=registry)

    def test_dry_run_and_replay_after_registry_removal(self):
        import subprocess
        with tempfile.TemporaryDirectory() as root:
            request = Path(root) / "request.json"
            request.write_text(json.dumps(REQUEST))
            target = Path(root) / "plan.json"
            command = [sys.executable, str(TOOLS / "learning_plan.py"), str(request),
                       "--overrides", '{"steps":500}']
            dry = json.loads(subprocess.check_output(command))
            self.assertEqual(list(Path(root).iterdir()), [request])
            self.assertEqual(dry["source"]["steps"], "override")
            self.assertEqual(dry["source"]["control_steps"], "play_control")
            self.assertEqual(dry["source"]["revision"], "request")
            self.assertEqual(dry["request"], REQUEST)
            self.assertEqual(dry["overrides"], {"steps": 500})
            self.assertEqual(len(dry["content_sha256"]), 64)
            local = Path(root) / "registry.json"
            local.write_text(plans.REGISTRY.read_text())
            plans.save(plans.resolve(REQUEST, overrides={"steps": 500}, registry=local), target)
            local.unlink()
            with self.assertRaises(FileExistsError):
                plans.save(dry, target)
            self.assertEqual(plans.replay(target), dry)
            dry["settings"]["steps"] = 999
            target.write_text(json.dumps(dry))
            with self.assertRaises(ValueError):
                plans.replay(target)

    def test_resolved_plan_owns_its_input_values(self):
        request = REQUEST.copy()
        overrides = {"seeds": [225]}
        plan = plans.resolve(request, overrides=overrides)
        request["dataset"] = "changed"
        overrides["seeds"].append(226)
        self.assertEqual(plan["request"]["dataset"], "E04-B")
        self.assertEqual(plan["overrides"], {"seeds": [225]})
        self.assertEqual(len(plans.c0_fits(plan)), 1)
