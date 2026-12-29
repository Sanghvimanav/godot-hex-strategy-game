"""Synthetic replay through the shared corpus and training decoder."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from ml.tests.test_tactical_corpus import synthetic_corpus
from full_game_dev import digest
from spatial_policy import fit, reference


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after project import")
class TrainingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        log = cls.enterClassContext((cls.folder / "verify.log").open("w"))
        cls.corpus = synthetic_corpus(cls.folder, os.environ["GODOT"], log)
        cls.first = fit(cls.corpus, cls.folder, epochs=1, seed=41)

    def test_replayed_holdout_scores_every_legal_order_twice_then_the_final_team(self):
        model = json.loads(Path(self.first["path"]).read_bytes())
        self.assertEqual(model["corpus_sha256"], self.corpus.sha256)
        self.assertEqual(model["train_ids_sha256"],
                         digest(self.corpus.manifest["splits"]["train"]))
        sides = set()
        for row in self.corpus.rows("holdout"):
            sides.add(row["state"]["observer_group"])
            result = reference(self.first, row["state"], row["inputs"], row["turn"])
            legal = row["inputs"]["legal_actions"]
            self.assertEqual(result["legal_count"], len(legal))
            self.assertEqual(len(result["actions"]), 3)
            self.assertEqual({a["unit_id"] for a in result["actions"]}, {a["unit_id"] for a in legal})
            self.assertTrue(all(a in legal for a in result["actions"]))
            scores = [entry["score"] for entry in result["trace"]]
            self.assertEqual(len(scores), 2 * len(legal) + 3)
            self.assertAlmostEqual(sum(scores[-3:]), result["score"])
            self.assertNotEqual(scores[0], scores[len(legal)])
        self.assertEqual(sides, {"terran", "zerg"})
