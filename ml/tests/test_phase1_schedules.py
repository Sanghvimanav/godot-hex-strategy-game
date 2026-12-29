"""Public fit and comparison behavior on synthetic decisions."""
import unittest

import torch

from ml.tests.test_phase1_score import example
from phase1_fit import fit


def decisions():
    return [dict(example(side, [2]), turn=i)
            for i in range(1, 11) for side in ("terran", "zerg")]


class Schedules(unittest.TestCase):
    def test_initialization_and_optimizer_do_not_change_batches(self):
        rows = decisions()

        def run(seed, sampler, opt):
            curve, weights = fit(rows, rows[:2], lambda: None, steps=2, optimizer=opt, rate=.003,
                                 scaling=True, seed=seed, sampler_seed=sampler)
            return curve["2"]["batch_sha256"], weights

        draws, first = run(225, 225, "SGD")
        replay, second = run(226, 225, "AdamW")
        self.assertEqual(draws, replay)
        self.assertTrue(any(not torch.equal(v, second[k]) for k, v in first.items()))
        self.assertNotEqual(draws, run(225, 226, "SGD")[0])

    def test_snapshots_match_uninterrupted_adamw_and_report_factions(self):
        rows = decisions()
        saved = {}
        args = dict(optimizer="AdamW", rate=.003, scaling=True)
        curve, _ = fit(rows, rows[:2], lambda: None, steps=3, checkpoints=(1, 3),
                       checkpoint=saved.__setitem__, **args)
        self.assertEqual(list(curve), ["1", "3"])
        self.assertEqual(curve["1"]["sampled_rows"], 16)
        self.assertEqual(curve["3"]["draws"], 48)
        self.assertEqual(curve["3"]["train_factions"]["terran"]["actors"], 10)
        for step in (1, 3):
            _, reference = fit(rows, rows[:2], lambda: None, steps=step, **args)
            for k, v in reference.items():
                self.assertTrue(torch.equal(saved[step][k], v))
