"""C0 recovery on synthetic data only."""
import json
from pathlib import Path
import tempfile
import unittest

import torch

from ml.tests.test_phase1_schedules import decisions
from ml.tests.test_learning_plan import REQUEST
from full_game_dev import digest
import learning_plan as plans
import c0_recovery as recovery


class Recovery(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.rows = [dict(row, key=i) for i, row in enumerate(decisions()*50)]
        self.held = [dict(row, key=i+1000) for i, row in enumerate((decisions()*3)[:44])]
        self.allocation = {"fixture": True}
        self.request = dict(REQUEST, data_sha256=digest(self.rows),
                            split_sha256=digest([self.allocation, self.held]))
        self.registry = self.root / "registry.json"
        self.registry.write_text(plans.REGISTRY.read_text())
        self.plan = plans.resolve(self.request, registry=self.registry,
                                  overrides=dict(optimizer="AdamW", rate=.003))

    def train(self, run, until, **options):
        return recovery.fit_c0(self.rows, self.held, self.allocation, options.pop("poll", lambda: None),
                               plan=self.plan, seed=225, root=self.root,
                               run=run, until=until, **options)

    def test_resume_after_registry_change_replays_every_update(self):
        baseline = self.train("baseline", 3)
        first = self.train("interrupted", 1)
        registry = json.loads(self.registry.read_text())
        registry["recommended"]["C0"] = "future"
        self.registry.write_text(json.dumps(registry))
        second = self.train("interrupted", 2, resume=first)
        final = self.train("interrupted", 3, resume=second)
        expected = baseline.read()
        actual = final.read()
        self.assertEqual(second.read()["step"], 2)
        self.assertEqual(actual["step"], 3)
        self.assertEqual(actual["batches"], expected["batches"])
        self.assertEqual(actual["optimizer"]["param_groups"][0]["lr"], .003)
        self.assertTrue(actual["optimizer"]["state"])
        torch.testing.assert_close(actual["optimizer"], expected["optimizer"], rtol=0, atol=0)
        torch.testing.assert_close(actual["weights"], expected["weights"], rtol=0, atol=0)
        self.assertEqual(actual["plan"], self.plan)

    def test_resume_polls_even_between_periodic_checks(self):
        first = self.train("paused", 1)

        def stop():
            raise RuntimeError("paused")

        with self.assertRaisesRegex(RuntimeError, "paused"):
            self.train("paused", 2, resume=first, poll=stop)
        self.assertFalse((self.root / "paused/2.pt").exists())
        self.assertEqual(first.read()["step"], 1)

    def artifact(self, name, value):
        import hashlib
        path = self.root / name
        torch.save(value, path)
        return recovery.Checkpoint(path, hashlib.sha256(path.read_bytes()).hexdigest())

    def test_exact_resume_refuses_incomplete_and_changed_inputs(self):
        first = self.train("fit", 1)
        state = first.read()
        for invalid in (state["weights"], dict(state, optimizer={}), dict(state, batches=[]),
                        dict(state, scheduler={}), dict(state, torch_rng=None),
                        dict(state, weights={}), dict(state, sampler_rng=None)):
            receipt = self.artifact("bad.pt", invalid)
            with self.assertRaises(ValueError):
                self.train("fit", 2, resume=receipt)
        for override in (dict(rate=.1), dict(optimizer="SGD"), dict(sampler_seed=2)):
            self.plan = plans.resolve(self.request, overrides=self.plan["overrides"] | override)
            with self.assertRaises(ValueError):
                self.train("fit", 2, resume=first)
        self.plan = state["plan"]
        for rows in (self.rows, self.held):
            rows.reverse()
            with self.assertRaises(ValueError):
                self.train("fit", 2, resume=first)
            rows.reverse()
        with self.assertRaises(FileExistsError):
            self.train("fit", 1)
        self.assertEqual(first.read()["step"], 1)

    def test_explicit_weights_only_warm_start_records_new_run_and_resets_optimizer(self):
        first = self.train("parent", 2)
        legacy = self.artifact("weights.pt", first.read()["weights"])
        self.plan = plans.resolve(self.request, overrides={"rate": .05})
        warm = recovery.WarmStart(legacy, "parent", 2, "switch from AdamW to SGD at .05")
        child = self.train("child", 1, warm_start=warm).read()
        self.assertEqual(child["step"], 1)
        self.assertEqual(child["optimizer"]["state"], {})
        self.assertEqual(child["parent"], dict(run="parent", step=2, sha256=legacy.sha256,
                         changes="switch from AdamW to SGD at .05"))
        self.assertEqual(child["plan"]["overrides"], {"rate": .05})
        cold = self.train("cold", 1).read()
        self.assertTrue(any(not torch.equal(t, cold["weights"][name])
                            for name, t in child["weights"].items()))
        with self.assertRaises(ValueError):
            self.train("parent", 1, warm_start=warm)
        with self.assertRaises(ValueError):
            self.train("other", 1, warm_start=recovery.WarmStart(
                self.artifact("other.pt", {}), "parent", 2, "different model"))

    def test_cleanup_protects_ancestors_pins_evidence_and_latest_valid_recovery(self):
        points = [self.train("source", 1)]
        for step in range(2, 6):
            points.append(self.train("source", step, resume=points[-1]))
        child = self.train("child", 1, warm_start=recovery.WarmStart(
            points[0], "source", 1, "restart optimizer"))
        inventory = points + [child]
        labels = dict(pinned={points[1].sha256}, evidence={points[2].sha256})
        self.assertEqual(recovery.cleanup_candidates(inventory, **labels), [points[3]])
        self.assertEqual(child.read()["parent"]["sha256"], points[0].sha256)
        self.assertEqual(child.path.stat().st_mode & 0o077, 0)
        points[-1].path.write_bytes(b"truncated")
        with self.assertRaises(ValueError):
            recovery.cleanup_candidates(inventory, **labels)
        self.assertEqual(points[3].read()["step"], 4)
