"""Synthetic replay through the shared corpus and training decoder."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest

from ml.tests.test_tactical_corpus import synthetic_corpus
from full_game_dev import digest
from spatial_policy import fit, reference


class FitBudgetTest(unittest.TestCase):
    def test_exhausted_c0_fit_stops_before_loading_examples_or_writing_weights(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with self.assertRaises(TimeoutError):
            fit(None, folder, epochs=1, seed=225, attention=True, remaining_seconds=0)
        self.assertFalse(list(folder.iterdir()))


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after project import")
class TrainingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        log = cls.enterClassContext((cls.folder / "verify.log").open("w"))
        cls.corpus = synthetic_corpus(cls.folder, os.environ["GODOT"], log)
        cls.first = fit(cls.corpus, cls.folder, epochs=1, seed=41)
        cls.hybrid = fit(cls.corpus, cls.folder / "hybrid", epochs=1, seed=41, attention=True)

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

    def test_empty_team_keeps_row_identity_without_changing_fit(self):
        from tactical_corpus import _Corpus
        manifest = self.corpus.manifest
        rows = {r["row_id"]: r for r in self.corpus.rows()}
        empty = self.corpus.rows()[0]
        empty["row_id"] = "no-orders"
        empty["inputs"]["legal_actions"] = []
        target = empty["labels"]["proposal"]
        target["plans"][target["selected_rank"]]["actions"] = []
        rows["no-orders"] = empty
        manifest["splits"]["train"].append("no-orders")
        augmented = _Corpus(manifest, rows)
        result = fit(augmented, self.folder / "empty", epochs=1, seed=41)
        model = json.loads(Path(result["path"]).read_bytes())
        self.assertEqual(model["rows"], 3)
        self.assertEqual(model["actor_targets"], 6)
        self.assertEqual(model["weights"], json.loads(Path(self.first["path"]).read_bytes())["weights"])
        manifest["splits"]["train"] = ["no-orders"]
        with self.assertRaisesRegex(ValueError, "no supervised actor"):
            fit(augmented, self.folder / "all-empty", epochs=1, seed=41)

    def test_resume_reproduces_fresh_fit_and_rejects_changed_identity(self):
        resumed = fit(self.corpus, self.folder, epochs=2, seed=41, resume=self.first)
        fresh = fit(self.corpus, self.folder / "repeat", epochs=2, seed=41)
        self.assertEqual(resumed["sha256"], fresh["sha256"])
        before, after = [json.loads(Path(d["path"]).read_bytes()) for d in (self.first, fresh)]
        self.assertLess(after["loss_before_step"], before["loss_before_step"])
        self.assertIsNone(after["parent"])
        self.assertTrue(25000 <= after["parameters"] <= 50000)
        self.assertLess(Path(fresh["path"]).stat().st_size, 1048576)
        for change in (dict(seed=42), dict(limit=1), dict(resume=dict(self.first, sha256="0"*64))):
            with self.assertRaises(ValueError):
                fit(self.corpus, self.folder, epochs=2, **(dict(seed=41, resume=self.first) | change))

    def test_edge_padding_does_not_wrap_and_visible_capabilities_affect_scores(self):
        # An isolated corner with one legal order. A -1 gather into the actual
        # last hex would pick up a distant unit beyond both convolution layers.
        actor = dict(unit_id=1, cell=[-6, 0], health=2, energy=1)
        rest = dict(unit_id=1, action_key="rest", path=[], end_point=actor["cell"])
        ability = dict(key="rest", type="slow ability", recharge=1)
        own = dict(name="terran", units=[actor])
        enemy = dict(name="zerg", units=[])
        state = dict(observer_group="terran", groups=[own, enemy], hex_radius=6, last_seen={},
                     command_hexes=dict(terran=[-6, 0], zerg=[6, 0]))
        caps = {"1": dict(sight_range=0, actions={"rest": ability})}
        inputs = dict(capabilities=caps, legal_actions=[rest])
        mask = {(-6, 0), (-5, 0), (6, 0)}

        def predict():
            return reference(self.first, state, inputs, 1, mask=mask)

        alone = predict()
        actor["effects"] = [dict(kind="Stun", duration=2)]
        self.assertNotEqual(alone["score"], predict()["score"])
        del actor["effects"]
        self.assertEqual(alone["actions"], [rest])
        enemy["units"].append(dict(unit_id=2, cell=[6, 0], health=3))
        caps["2"] = dict(sight_range=1, actions={})
        self.assertEqual(alone, predict())
        enemy["units"][0]["cell"] = actor["cell"]
        together = predict()
        actor["health"] += 1
        self.assertNotEqual(together["score"], predict()["score"])
        enemy["units"][0]["cell"] = [6, 0]
        actor["health"] -= 1
        ability["recharge"] = 2
        self.assertNotEqual(alone["score"], predict()["score"])
        with self.assertRaises(ValueError):
            reference(dict(self.first, format="unknown"), state, inputs, 1)

    def test_native_export_scores_and_orders_match_for_both_seats(self):
        from proposal_parity import check
        report = check(os.environ["GODOT"], self.first)
        self.assertEqual(set(report), {"terran", "zerg"})
        for seat in report.values():
            self.assertEqual(seat["sha256"], self.first["sha256"])
            self.assertGreater(seat["scores_checked"], 3)
            self.assertTrue(seat["early"]["early_submit"])

    def test_replay_preserves_checkpoint_and_separate_phase_timings(self):
        from proposal_comparison import rehearse, verify_pair
        folder = self.folder / "replay"
        godot = os.environ["GODOT"]
        plan, attempt = rehearse(folder, godot, self.first)
        self.assertEqual(plan["checkpoint"], self.first)
        self.assertEqual(verify_pair(plan, folder, godot, 30), attempt)
        for game in json.loads((folder / "rehearse.json").read_bytes())["games"]:
            turn, = game["history"]
            timings = turn["proposal_timing_usec"]
            self.assertEqual(set(timings), {"load", "encoding", "inference", "search"})
            self.assertTrue(all(value > 0 for value in timings.values()))
            self.assertLessEqual(sum(timings.values()), turn["work"][game["challenger_group"]]["completed_usec"])

    def test_invalid_retained_identity_or_architecture_refused_before_play(self):
        from proposal_comparison import rehearse
        path = self.folder / "bad.json"
        model = json.loads(Path(self.first["path"]).read_bytes())
        for descriptor in (dict(self.first, sha256="0"*64), dict(self.first, corpus_sha256="0"*64)):
            with self.assertRaisesRegex(ValueError, "checkpoint"):
                rehearse(self.folder / "invalid", os.environ["GODOT"], descriptor)
        for change in (dict(format="unsupported"), dict(attention=True), dict(hex_width=99),
                       dict(weights={**model["weights"], "project.weight": [[0]]})):
            path.write_text(json.dumps(model | change))
            descriptor = dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            with self.assertRaisesRegex(ValueError, "checkpoint"):
                rehearse(self.folder / "invalid", os.environ["GODOT"], descriptor)

    def test_distant_interception_and_separated_teammate_use_only_observed_entities(self):
        guard = dict(unit_id=1, cell=[-4, 0], health=2)
        scout = dict(unit_id=2, cell=[4, 0], health=1)
        runner = dict(unit_id=3, cell=[3, 0], health=2)
        own = dict(name="terran", units=[guard, scout])
        enemy = dict(name="zerg", units=[runner])
        state = dict(observer_group="terran", groups=[own, enemy], hex_radius=6, last_seen={},
                     command_hexes=dict(terran=[0, 0], zerg=[6, 0]))
        move = dict(key="move", type="fast move", max_range=1)
        caps = {str(i): dict(sight_range=1, actions=dict(move=move)) for i in (1, 2, 3)}
        # Guard advances to intercept the runner heading for home. The scout
        # can see the runner, beyond both convolution layers from the guard.
        orders = [dict(unit_id=i, action_key="move", path=[[q, 0]], end_point=[q, 0])
                  for i, q in ((1, -3), (1, -5), (2, 3), (2, 5))]
        inputs = dict(capabilities=caps, legal_actions=orders)

        def predict(checkpoint=None):
            return reference(checkpoint or self.hybrid, state, inputs, 2)

        cnn, team = predict(self.first), predict()
        self.assertEqual({a["unit_id"] for a in team["actions"]}, {1, 2})
        self.assertNotEqual(team["trace"][0], team["trace"][4])
        caps["3"]["actions"] = {"move": dict(move, max_range=3)}
        self.assertEqual(cnn["trace"][0], predict(self.first)["trace"][0])
        self.assertNotEqual(team["trace"][0]["score"], predict()["trace"][0]["score"])
        caps["3"]["actions"]["move"]["max_range"] = 1
        state["command_hexes"]["terran"] = [0, 1]
        self.assertNotEqual(team["trace"][0]["score"], predict()["trace"][0]["score"])

        own["units"].pop()
        enemy["units"].clear()
        del caps["2"], caps["3"], orders[2:]
        alone = predict()
        self.assertEqual(len(alone["actions"]), 1)
        state["last_seen"]["3"] = dict(unit=runner, turn=1)
        self.assertEqual(alone, predict())

    def test_hybrid_matches_training_and_replays_both_seats(self):
        from proposal_comparison import rehearse, verify_pair
        from proposal_parity import check
        godot = os.environ["GODOT"]
        report = check(godot, self.hybrid)
        for side in ("terran", "zerg"):
            self.assertEqual(report[side]["sha256"], self.hybrid["sha256"])
        folder = self.folder / "hybrid-replay"
        plan, attempt = rehearse(folder, godot, self.hybrid)
        self.assertEqual(plan["checkpoint"], self.hybrid)
        self.assertEqual(verify_pair(plan, folder, godot, 30), attempt)

    def test_matched_attention_report_tracks_changed_teams_and_compute(self):
        from spatial_policy import compare_attention
        report = compare_attention(self.corpus, self.first, self.hybrid)
        self.assertEqual(report["controls"]["corpus_sha256"], self.corpus.sha256)
        self.assertEqual(report["cnn"]["sha256"], self.first["sha256"])
        self.assertEqual(report["hybrid"]["sha256"], self.hybrid["sha256"])
        self.assertTrue(25000 <= report["hybrid"]["parameters"] <= 50000)
        self.assertGreater(report["hybrid"]["native_macs"], report["cnn"]["native_macs"])
        expected = []
        for row in self.corpus.rows("holdout"):
            orders = [reference(d, row["state"], row["inputs"], row["turn"])["actions"]
                      for d in (self.first, self.hybrid)]
            if orders[0] != orders[1]:
                expected.append(row["row_id"])
        self.assertEqual(report["changed_ids"], expected)
        self.assertEqual(report["decisions"], 2)
        other = fit(self.corpus, self.folder / "different", epochs=1, seed=42)
        with self.assertRaises(ValueError):
            compare_attention(self.corpus, other, self.hybrid)
        with self.assertRaises(ValueError):
            fit(self.corpus, self.folder, epochs=2, seed=41, resume=self.hybrid)
