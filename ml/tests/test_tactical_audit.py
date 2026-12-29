"""Audit only temporary synthetic Sentinel pairs."""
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
