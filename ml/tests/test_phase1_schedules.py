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

    def test_snapshots_require_scaling(self):
        rows = decisions()
        with self.assertRaisesRegex(ValueError, "scaling"):
            fit(rows, rows[:2], lambda: None, steps=1, optimizer="SGD", rate=.1,
                checkpoints=(1,), checkpoint=lambda step, weights: None)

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

    def comparison(self, outcomes):
        from full_game_dev import digest
        from tactical_openings import opening

        starts = list(range(20021, 20041))
        initializations = list(range(225, 230))*4
        pools = {name: [opening(seed)["initial"]] for name, seed in
                 zip(("training", "diagnostic", "selection", "v22"), (10201, 20012, 20013, 20014))}
        pools["development"] = [opening(seed)["initial"] for seed in starts]
        history = dict(rehearsal=[], calibration=[], comparison=[], reserved=[], practice=[])
        allocation = dict(pool="development", pools=pools, history=history)
        protocol = dict(openings=starts, initializations=initializations, allocation_sha256=digest(allocation))
        frozen = {str(seed): dict(pool="development", seeds=starts[i::5],
                                  reservation_sha256=digest([pools, history]),
                                  control=dict(sha256=digest([seed, 200])),
                                  checkpoint=dict(sha256=digest([seed, 500])))
                  for i, seed in enumerate(range(225, 230))}
        pairs = [dict(attempt=dict(seed=starts[i], failure=None, plan_sha256=digest(frozen[str(initializations[i])])),
                      outcomes=result) for i, result in enumerate(outcomes)]
        return dict(pairs=pairs, protocol=protocol, allocation=allocation, frozen=frozen)

    def test_games_bind_swaps_to_reserved_openings_and_both_frozen_models(self):
        from phase1_schedules import games

        for invalid in ("duplicate", "order", "allocation", "control", "checkpoint", "failed", "seed"):
            args = self.comparison([("win", "win")]*20)
            pairs = args["pairs"]
            if invalid == "duplicate":
                pairs[-1] = pairs[4]
            elif invalid == "order":
                pairs.reverse()
            elif invalid == "allocation":
                args["allocation"]["pools"]["development"].pop()
            elif invalid == "failed":
                pairs[-1]["attempt"]["failure"] = "TimeoutError"
            elif invalid == "seed":
                args["protocol"]["initializations"].reverse()
            else:
                args["frozen"]["229"][invalid]["sha256"] = "a"*64
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                games(**args)

    def test_games_bootstrap_whole_openings_and_require_complete_evidence(self):
        from phase1_schedules import games

        def score(results):
            return games(**self.comparison(results))

        split = score([("win", "loss")]*20)
        self.assertEqual(split["primary"]["interval"], [.5, .5])
        self.assertEqual(split["terran"]["win"], 20)
        self.assertFalse(split["recommend"])
        self.assertEqual(score([("win", "win")]*19)["pending"], 1)
        self.assertFalse(score([("win", "win")]*19)["recommend"])
        capped = score([("win", "cap")]*20)
        self.assertFalse(capped["recommend"])
        self.assertEqual(capped["primary"]["mean"], .75)
        self.assertEqual(capped["caps_as_losses"]["mean"], .5)
        self.assertTrue(score([("win", "draw")]*20)["recommend"])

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
