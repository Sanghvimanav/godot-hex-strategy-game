"""Replay-only corpus checks on temporary scripted games."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from ml.tests.test_tactical_training import synthetic_pair
from tactical_openings import opening
from tactical_reservations import reserve_openings
from tactical_training import export_pair
from tactical_corpus import build_corpus


def synthetic_sources(folder, godot, log):
    seeds = [10201, 10203]
    paths = []
    hashes = []
    for seed in seeds:
        path = folder / str(seed)
        path.mkdir()
        paths.append(path)
        plan = json.loads(synthetic_pair(path, godot, seed, search=True, after_rest=seed == 10203).read_bytes())
        hashes.extend(plan["registry"]["datasets"][1]["trace_sha256"])
    plan["registry"]["datasets"][1].update(seeds=seeds, trace_sha256=hashes)
    target = folder / "generation.json"
    target.write_text(json.dumps(plan))
    pairs = [(export_pair(path, target, godot, log), path) for path in paths]
    pools = dict(training=seeds, development=[20011], diagnostic=[20012], selection=[20013], v22=[20014])
    return pairs, target, {k: [opening(seed)["initial"] for seed in v] for k, v in pools.items()}


def reserve(pools):
    return reserve_openings(pools, dict(rehearsal=[], calibration=[], comparison=[], reserved=[]))


def synthetic_corpus(folder, godot, log):
    pairs, target, pools = synthetic_sources(folder, godot, log)
    return build_corpus(pairs, target, godot, log, reservation=reserve(pools),
                        splits={10201: "train", 10203: "holdout"})


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after project import")
class CorpusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.godot = os.environ["GODOT"]
        cls.log = cls.enterClassContext((folder / "verify.log").open("w"))
        cls.pairs, cls.target, cls.pools = synthetic_sources(folder, cls.godot, cls.log)
        cls.options = dict(reservation=reserve(cls.pools), splits={10201: "train", 10203: "holdout"})

        cls.corpus = build_corpus(cls.pairs, cls.target, cls.godot, cls.log, **cls.options)

    def build(self, pairs, **changes):
        return build_corpus(pairs, self.target, self.godot, self.log, **(self.options | changes))

    def test_replay_rebuild_preserves_complete_targets_and_one_copy_per_decision(self):
        corpus = self.corpus
        other = self.build(self.pairs[::-1], expected_sha256=corpus.sha256)
        self.assertEqual(corpus.sha256, other.sha256)
        self.assertEqual(corpus.manifest["distinct"], 4)
        self.assertEqual(corpus.manifest["supervised"], 8)
        for split, (bundle, _) in zip(("train", "holdout"), self.pairs):
            rows = corpus.rows(split)
            self.assertEqual(len(rows), 2)
            self.assertEqual([r["row_id"] for r in rows], [r["row_id"] for r in other.rows(split)])
            for row in rows:
                raw = next(r for r in bundle["rows"] if r["source"] == row["source"])
                self.assertEqual(row["inputs"], raw["inputs"])
                self.assertEqual(row["state"], raw["state"])
                self.assertEqual(row["labels"], raw["labels"])
                self.assertEqual(len(row["labels"]["actions"]), 3)
                expected = [dict(state=r["state"], inputs=r["inputs"], turn=1)
                            for r in bundle["rows"] if r["source"]["game_id"] == raw["source"]["game_id"]
                            and r["source"]["perspective_group"] == raw["source"]["perspective_group"]
                            and r["source"]["turn"] < row["turn"]]
                self.assertEqual(len(expected), int(split == "holdout"))
                self.assertEqual(row["history"], expected)

    def test_every_pair_requires_reserved_training_membership_and_one_split(self):
        with self.assertRaisesRegex(ValueError, "reserved"):
            self.build(self.pairs, reservation=reserve(dict(self.pools, training=self.pools["training"][:1])))
        for splits in ({10201: "train"}, {10201: "train", 10203: "v22"},
                       {10201: "train", 10203: "holdout", 10204: "train"}):
            with self.assertRaisesRegex(ValueError, "split"):
                self.build(self.pairs, splits=splits)

    def test_nested_subsets_are_exact_and_an_arm_cannot_relabel_another(self):
        corpus = self.corpus
        small = corpus.rows(limit=1)
        self.assertEqual(small, corpus.rows(limit=2)[:1])
        small[0]["labels"].clear()
        self.assertIn("proposal", corpus.rows()[0]["labels"])
        for limit in (0, True, 178):
            with self.assertRaises(ValueError):
                corpus.rows(limit=limit)

    def test_frozen_corpus_rejects_swapped_splits(self):
        with self.assertRaisesRegex(ValueError, "digest"):
            self.build(self.pairs, splits={10201: "holdout", 10203: "train"},
                       expected_sha256=self.corpus.sha256)

    def test_replay_rejects_an_altered_team_target(self):
        (bundle, path), other = self.pairs
        altered = json.loads(json.dumps(bundle))
        proposal = altered["rows"][0]["labels"]["proposal"]
        proposal["plans"][proposal["selected_rank"]]["actions"].pop()
        with self.assertRaisesRegex(ValueError, "replay"):
            self.build([(altered, path), other])
