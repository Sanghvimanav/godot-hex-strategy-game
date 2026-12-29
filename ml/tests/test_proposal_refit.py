"""Synthetic A refit only. No historical weights or evaluation games."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from ml.tests.test_tactical_corpus import synthetic_corpus


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after import")
class RefitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.godot = os.environ["GODOT"]
        with (cls.root / "verify.log").open("w") as log:
            cls.corpus = synthetic_corpus(cls.root, cls.godot, log)

    def test_resumed_control_matches_uninterrupted_fit_and_both_cpu_seats(self):
        from proposal_refit import fit
        from proposal_parity import check
        first, _, final = fit(self.corpus, self.root / "run", seed=11)
        _, resumed = fit(self.corpus, self.root / "resume", seed=11, resume=first)
        self.assertEqual(final["sha256"], resumed["sha256"])
        self.assertGreater(final["elapsed_seconds"], 0)
        model = json.loads(Path(final["path"]).read_bytes())
        self.assertEqual(model["corpus_sha256"], self.corpus.sha256)
        self.assertEqual(model["rows"], 2)
        self.assertEqual(model["seed"], 11)
        self.assertEqual(len(model["feature_order"]), 19)
        self.assertEqual(model["feature_order"][2], "max_range")
        self.assertIsNone(model["parent"])
        self.assertEqual(model["ancestry"], [])
        self.assertLess(final["loss"], first["loss"])
        self.assertEqual(set(check(self.godot, resumed)), {"terran", "zerg"})
        for change in (dict(seed=12), dict(seed=11, limit=1)):
            with self.assertRaisesRegex(ValueError, "resume"):
                fit(self.corpus, self.root / "bad", resume=first, **change)

    def test_matched_replays_report_predictions_and_changes_without_touching_reference(self):
        import hashlib
        from proposal_refit import compare, fit
        control = fit(self.corpus, self.root / "control", seed=11)[-1]
        reference = self.root / "stand-in.json"
        raw = json.dumps(dict(format="tactical_orders_v1", weights=[2] + [0]*18,
                              epoch=3, rows=4, source_id="fixture", datasets={"fixture": {}},
                              plan_sha256="f"*64, parent=None, ancestry=[])).encode()
        reference.write_bytes(raw)
        pinned = dict(path=str(reference), sha256=hashlib.sha256(raw).hexdigest())
        report = compare(self.godot, self.root, control, pinned)
        self.assertEqual(reference.read_bytes(), raw)
        self.assertIsNone(report["data_effect"])
        self.assertEqual(set(report["seats"]), {"terran", "zerg"})
        for seat in report["seats"].values():
            self.assertEqual(seat["reference"]["score"], 6)
            self.assertNotEqual(seat["score_delta"], 0)
            self.assertEqual(len(seat["control"]["submitted"]), 3)
            self.assertIsInstance(seat["candidate_changes"], bool)
            self.assertIsInstance(seat["orders_changed"], bool)
