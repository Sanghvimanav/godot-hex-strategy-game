"""Synthetic search and temporary local checkpoints only."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from ml.tests.test_tactical_training import PROJECT, synthetic_pair


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after project import")
class ProposalModelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tactical_training import export_pair
        cls.folder = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.godot = os.environ["GODOT"]
        cls.log = cls.enterClassContext((cls.folder / "verify.log").open("w"))
        cls.plan = synthetic_pair(cls.folder, cls.godot, search=True)
        cls.bundle = export_pair(cls.folder, cls.plan, cls.godot, cls.log)
        cls.args = ([(cls.bundle, cls.folder)], cls.plan, cls.godot, cls.log)

    def test_epochs_compare_identical_supervised_rows_and_resume_exactly(self):
        from proposal_model import train
        first, second = train(*self.args, self.folder / "run", epochs=2)
        self.assertEqual([first["rows"], second["rows"]], [4, 4])
        self.assertLess(second["loss"], first["loss"])
        resumed, = train(*self.args, self.folder / "resume", epochs=2, resume=first)
        self.assertEqual(resumed["sha256"], second["sha256"])
        self.assertEqual(hashlib.sha256(Path(resumed["path"]).read_bytes()).hexdigest(), second["sha256"])
        with self.assertRaisesRegex(ValueError, "digest"):
            train(*self.args, self.folder, resume=dict(first, sha256="0"*64))

    def test_new_generation_binds_actual_parent_and_prior_openings(self):
        from proposal_model import train
        from tactical_training import export_pair
        first, = train(*self.args, self.folder / "parent", epochs=1)
        folder = self.folder / "next"
        folder.mkdir()
        plan = synthetic_pair(folder, self.godot, seed=10004, search=True)
        data = json.loads(plan.read_bytes())
        data["source_id"] = "generation-2"
        data["registry"]["datasets"][1]["source_id"] = "generation-2"
        data["registry"]["datasets"].append(json.loads(self.plan.read_bytes())["registry"]["datasets"][1])
        data["ancestry"] = [dict(sha256=first["sha256"], sources=["generation-1"], parent=None)]
        record = data["record"]
        record["pipeline"]["training_source_ids"].append("generation-2")
        record["data_sources"].append(dict(source_id="generation-2", role="self_play_training"))
        record["frozen_conditions"]["challenger"]["model_or_checkpoint"] = first["sha256"]
        plan.write_text(json.dumps(data))
        parent = Path(first["path"])
        pair = export_pair(folder, plan, self.godot, self.log, checkpoint=parent)
        args = ([(pair, folder)], plan, self.godot, self.log)
        child, = train(*args, folder, checkpoint=parent, epochs=1)
        self.assertEqual(child["parent"], first["sha256"])
        data["registry"]["datasets"][-1]["seeds"] = [10003]
        plan.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "ancestry"):
            train(*args, folder, checkpoint=parent)

    def test_shared_checkpoint_supplies_both_arena_seats(self):
        from proposal_model import train, propose
        report, = train(*self.args, self.folder / "arena", epochs=1)
        model = json.loads(Path(report["path"]).read_bytes())
        result = self.folder / "result.json"
        command = [self.godot, "--headless", "--log-file", self.folder / "arena.log",
                   "--path", PROJECT, "res://tests/proposal_arena.tscn", "--",
                   self.folder / "opening.json", result, report["path"], report["sha256"]]
        subprocess.run(command, check=True, timeout=20)
        played = json.loads(result.read_bytes())
        for row in self.bundle["rows"][:2]:
            seat = played[row["state"]["observer_group"]]
            expected = propose(row["state"], row["inputs"], model)
            proposal = seat["proposal"]
            self.assertEqual(proposal["sha256"], report["sha256"])
            self.assertEqual(proposal["actions"], expected["actions"])
            self.assertAlmostEqual(proposal["score"], expected["score"], places=5)
            self.assertEqual(proposal["legal_count"], len(row["inputs"]["legal_actions"]))
            self.assertIn(proposal["actions"], seat["candidates"])
            self.assertLessEqual(seat["simulations"], 16)
            for orders in (proposal["actions"], seat["submitted"]):
                self.assertEqual(len(set(a["unit_id"] for a in orders)), 3)
                for action in orders:
                    self.assertIn(action, row["inputs"]["legal_actions"])
        self.assertTrue(any(seat["proposal"]["replaced"] for seat in played.values()))

    def test_arena_refuses_unidentified_weights_even_under_a_new_digest(self):
        path = self.folder / "unidentified.json"
        path.write_text(json.dumps(dict(format="tactical_orders_v1", weights=[0.0]*19)))
        result = self.folder / "invalid.json"
        command = [self.godot, "--headless", "--log-file", self.folder / "invalid.log",
                   "--path", PROJECT, "res://tests/proposal_arena.tscn", "--",
                   self.folder / "opening.json", result, path, hashlib.sha256(path.read_bytes()).hexdigest()]
        self.assertNotEqual(subprocess.run(command, timeout=20).returncode, 0)
        self.assertFalse(result.exists())

    def test_range_adjustment_changes_encoding_even_for_same_legal_attack(self):
        from proposal_model import features
        row = self.bundle["rows"][0]
        inputs = json.loads(json.dumps(row["inputs"]))
        shot = next(a for a in inputs["legal_actions"] if a["action_key"] == "attack_short")
        before = features(row["state"], inputs, shot, [])
        inputs["capabilities"]["1"]["actions"]["attack_short"]["max_range"] = 2
        self.assertNotEqual(before, features(row["state"], inputs, shot, []))

    def test_no_budget_cannot_publish_a_checkpoint(self):
        from proposal_model import train
        output = self.folder / "expired"
        with self.assertRaises(TimeoutError):
            train(*self.args, output, remaining_seconds=0)
        self.assertFalse(output.exists())
