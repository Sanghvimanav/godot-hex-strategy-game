"""Audit only temporary synthetic Sentinel pairs."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest

from ml.tests.test_tactical_training import synthetic_pair


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after project import")
class TacticalAuditTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tactical_training import export_pair
        cls.folder = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        godot = os.environ["GODOT"]
        log = cls.enterClassContext((cls.folder / "audit.log").open("w"))
        cls.plan = synthetic_pair(cls.folder, godot, search=True)
        cls.args = cls.plan, godot, log
        cls.bundle = export_pair(cls.folder, *cls.args)

    def test_repeated_teachers_count_once_but_fallback_history_survives(self):
        from tactical_audit import audit_generation
        result = audit_generation([(self.bundle, self.folder)], *self.args)
        self.assertEqual(result.report["supervised"], 4)
        self.assertEqual(result.report["distinct"], 2)
        self.assertEqual(result.report["fallback"], len(self.bundle["rows"]) - 4)
        self.assertEqual(result.report["sources"][0]["trace_sha256"],
                         self.bundle["training_export"]["trace_sha256"])
        self.assertNotIn("legal_actions", json.dumps(result.report))
        self.assertEqual(result.pairs, [self.bundle])

    def test_missing_or_repeated_registered_pair_is_ineligible(self):
        from tactical_audit import audit_generation
        for pairs in ([], [(self.bundle, self.folder)] * 2):
            with self.assertRaisesRegex(ValueError, "registered"):
                audit_generation(pairs, *self.args)


    def test_altered_trace_missing_evidence_and_reordered_history_fail(self):
        from tactical_audit import audit_generation
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with self.assertRaises(FileNotFoundError):
            audit_generation([(self.bundle, folder)], *self.args)
        (folder / "play.json").write_bytes((self.folder / "play.json").read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "trace"):
            audit_generation([(self.bundle, folder)], *self.args)
        reversed_history = dict(self.bundle, rows=list(reversed(self.bundle["rows"])))
        with self.assertRaisesRegex(ValueError, "replay"):
            audit_generation([(reversed_history, self.folder)], *self.args)

    def test_parent_must_attest_to_the_declared_training_sources(self):
        from tactical_audit import audit_generation
        from tactical_training import export_pair
        checkpoint = self.folder / "parent.json"
        checkpoint.write_text(json.dumps(dict(format="tactical_orders_v1", weights=[0]*19,
                                              source_id="unrelated", parent=None,
                                              ancestry=[], datasets={})))
        parent = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
        data = json.loads(self.plan.read_bytes())
        record = data["record"]
        record["frozen_conditions"]["challenger"]["model_or_checkpoint"] = parent
        record["pipeline"]["training_source_ids"].append("prior")
        record["data_sources"].append(dict(source_id="prior", role="self_play_training"))
        data["registry"]["datasets"].append(dict(source_id="prior", pool="development",
                                                 training=True, seeds=[10004], trace_sha256=["b"*64]))
        data["ancestry"] = [dict(sha256=parent, sources=["prior"], parent=None)]
        path = self.folder / "child.json"
        path.write_text(json.dumps(data))
        args = path, *self.args[1:]
        bundle = export_pair(self.folder, *args, checkpoint=checkpoint)
        with self.assertRaisesRegex(ValueError, "ancestry"):
            audit_generation([(bundle, self.folder)], *args, checkpoint=checkpoint)


class DecisionTest(unittest.TestCase):
    def test_conflicting_orders_are_visible_and_counted_separately(self):
        from tactical_audit import summarize_decisions, decision_id

        def row(action):
            proposal = dict(selected_rank=1, plans=[{}, dict(actions=[action])])
            return dict(state={"turn": 1}, inputs={}, labels=dict(proposal=proposal))

        rows = [row("rest"), row("rest"), row("move")]
        result = summarize_decisions(rows)
        self.assertEqual(result["distinct"], 2)
        self.assertEqual(result["supervised"], 3)
        conflict, = result["conflicts"]
        self.assertEqual(conflict["decisions"], sorted({decision_id(r) for r in rows}))
        self.assertEqual(result, summarize_decisions(reversed(rows)))
