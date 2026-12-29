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
