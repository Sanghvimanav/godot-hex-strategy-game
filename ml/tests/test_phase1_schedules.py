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


def matrix():
    def point():
        return dict(train=dict(loss=1.8, correct=99, actors=198),
                    held=dict(loss=2.01, correct=29, actors=99, accuracy=29/99),
                    seconds=10, batch_sha256="a"*64)

    return {(n, opt, seed): {str(i): point() for i in (200, 500, 1000, 2000, 5000)}
            for n in (178, 1000) for opt in ("SGD", "AdamW") for seed in range(225, 230)}


class Analysis(unittest.TestCase):
    def test_matched_deltas_and_selection_require_joint_improvements(self):
        from phase1_schedules import analyze

        fits = matrix()
        self.assertIsNone(analyze(fits)["selected"])
        for seed in range(225, 230):
            for step in ("500", "1000"):
                hits = 31 if seed < 229 else 29
                fits[1000, "AdamW", seed][step]["held"].update(loss=1.9, correct=hits, accuracy=hits/99)
            # More hits on average, but fewer seeds improve both measures.
            if seed < 228:
                fits[178, "SGD", seed]["500"]["held"].update(loss=1., correct=50, accuracy=50/99)
        result = analyze(fits)
        self.assertEqual(result["selected"], dict(tier=1000, optimizer="AdamW", update=500))
        for contrast in ("updates", "optimizer", "tier"):
            row, = [r for r in result["contrasts"] if r["contrast"] == contrast
                    and r["tier"] == 1000 and r["optimizer"] == "AdamW" and r["update"] == 500]
            self.assertAlmostEqual(row["held_loss"]["mean"], -.11)
            self.assertEqual(row["held_hits"]["values"], [2, 2, 2, 2, 0])

    def test_unmatched_or_partial_runs_block_selection(self):
        from phase1_schedules import analyze

        for field, value in [("batch_sha256", "f"*64), ("held", dict(actors=98))]:
            fits = matrix()
            fits[178, "AdamW", 227]["500"][field] = value
            with self.assertRaises(ValueError):
                analyze(fits)
        del fits[1000, "AdamW", 229]["5000"]
        with self.assertRaisesRegex(ValueError, "incomplete"):
            analyze(fits)

    def test_games_bootstrap_whole_openings_and_require_complete_evidence(self):
        from phase1_schedules import games

        split = games([("win", "loss")]*20)
        self.assertEqual(split["primary"]["interval"], [.5, .5])
        self.assertEqual(split["terran"]["win"], 20)
        self.assertFalse(split["recommend"])
        self.assertEqual(games([("win", "win")]*19)["pending"], 1)
        self.assertFalse(games([("win", "win")]*19)["recommend"])
        capped = games([("win", "cap")]*20)
        self.assertFalse(capped["recommend"])
        self.assertEqual(capped["primary"]["mean"], .75)
        self.assertEqual(capped["caps_as_losses"]["mean"], .5)
        self.assertTrue(games([("win", "draw")]*20)["recommend"])

    def test_export_limits_public_data_to_fit_statistics_and_contrasts(self):
        import csv
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from phase1_schedules import export

        fits = []
        for (n, opt, seed), curve in matrix().items():
            for step, point in curve.items():
                for key in ("train_factions", "factions"):
                    point[key] = {side: dict(loss=1., actors=count, correct=10)
                                  for side, count in (("terran", 45), ("zerg", 54))}
                point.update(sampled_rows=n, draws=int(step)*16, path="private")
            fits.append(dict(tier=n, optimizer=opt, seed=seed, curve=curve, seconds=123))
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "export"
            export(fits, target)
            rows = list(csv.DictReader((target/"checkpoints.csv").read_text().splitlines()))
            self.assertEqual(len(rows), 100)
            self.assertEqual(rows[0]["held_zerg_actors"], "54")
            self.assertNotIn("path", rows[0])
            self.assertNotIn("batch_sha256", rows[0])
            self.assertEqual(len((target/"contrasts.csv").read_text().splitlines()), 37)
            self.assertEqual((target/"fits.csv").read_text().count("miss"), 20)
