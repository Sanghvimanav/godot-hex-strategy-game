"""Model B on replay-verified synthetic decisions only."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from ml.tests.test_tactical_corpus import synthetic_corpus


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after import")
class TacticalPolicyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.godot = os.environ["GODOT"]
        with (cls.root / "verify.log").open("w") as log:
            cls.corpus = synthetic_corpus(cls.root, cls.godot, log)

    def test_refit_preserves_examples_and_controls(self):
        import proposal_refit
        import tactical_policy
        a = proposal_refit.fit(self.corpus, self.root / "a", seed=11)[-1]
        b = tactical_policy.fit(self.corpus, self.root / "b", seed=11)[-1]
        control, enhanced = [json.loads(Path(c["path"]).read_bytes()) for c in (a, b)]
        for key in ("datasets", "seed", "optimizer", "learning_rate", "objective", "decoder_sweeps"):
            self.assertEqual(control[key], enhanced[key])
        self.assertEqual(enhanced["feature_order"][:19], control["feature_order"])
        self.assertEqual(enhanced["parameter_count"], 49)
        self.assertGreater(b["feature_seconds"], 0)

    def test_both_seats_reproduce_all_scores_and_replay_orders_with_cost(self):
        from proposal_comparison import rehearse, verify_pair
        from proposal_parity import check
        from tactical_policy import fit
        checkpoint = fit(self.corpus, self.root / "native", seed=11)[-1]
        report = check(self.godot, checkpoint)
        folder = self.root / "replay"
        plan, attempt = rehearse(folder, self.godot, checkpoint)
        self.assertEqual(verify_pair(plan, folder, self.godot, 45), attempt)
        games = json.loads((folder / "rehearse.json").read_bytes())["games"]
        self.assertEqual({g["challenger_group"] for g in games}, {"terran", "zerg"})
        for game in games:
            turn, = game["history"]
            side = game["challenger_group"]
            self.assertEqual(turn[side + "_actions"], report[side]["arena"]["submitted"])
            self.assertTrue(all(t > 0 for t in turn["proposal_timing_usec"].values()))
