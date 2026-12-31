"""No real credentials, private data, measurements, Godot or weights."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import factory_science as science
import science_protocol as protocol
from research_resources import Conditions


class Science(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.folder = self.root / "input"
        self.folder.mkdir()
        (self.folder / "enabled").write_text("319/266/S01")
        self.worker = science.Training(self.root, probe=lambda: Conditions(True, False, False, True))
        self.worker.controller.start("fixture")
        self.enterContext(patch.multiple(science, PRIVATE=self.root, FOLDER=self.folder))
        self.enterContext(patch.object(science, "git"))
        self.enterContext(patch.object(science, "publish"))
        self.enterContext(patch.object(science, "run"))
        self.fit = self.enterContext(patch.object(science, "fit"))
        history = dict(reserved=[], comparison=[], rehearsal=[], calibration=[])
        with patch.object(protocol, "select", return_value={}), patch.object(
                protocol, "checked", return_value=dict(history=history, pools={})):
            self.plan = protocol.propose(self.folder, "a"*40, {}, {}, science.now().isoformat())
        self.review = dict(sha256=science.digest(science.encode(self.plan)), decision="pass",
                           checks=dict.fromkeys(science.CHECKS, True), reason="fixture")

    def execute(self):
        science.execute(self.worker, self.plan, self.review)

    def test_reject_stale_partial_and_unreviewed(self):
        for changes in (dict(checks={}), dict(decision="hold"), dict(reason=""),
                        dict(checks=dict.fromkeys(science.CHECKS, 1)), dict(sha256="0"*64)):
            self.assertFalse(science.approved(self.review | changes, self.review["sha256"]))
        self.plan["records"][0]["frozen_conditions"]["generation"] = 2
        with self.assertRaisesRegex(ValueError, "scientific hold"):
            self.execute()
        self.fit.assert_not_called()
        self.assertFalse((self.root / "v2-approval.json").exists())

    def test_reserve_poll_settle_and_never_retry(self):
        def fixture(folder, record, poll, deadline):
            for _ in range(12):
                poll(2)
            science.write(folder / "metrics.json", dict(unique=16, changed=2, caps=0,
                          parent=[1, 1], child=[1, 1], decision="stop"))
            return b"fixture"
        self.fit.side_effect = fixture
        self.execute()
        self.assertEqual(self.worker.report()["games"]["used"], 24)
        self.assertFalse((self.root / "v2-approval.json").exists())
        with self.assertRaises(ValueError):
            self.execute()
        self.fit.assert_called_once()

    def test_revocation_charges_and_stops(self):
        def revoke(folder, record, poll, deadline):
            poll(2)
            (folder / "enabled").unlink()
            poll()
        self.fit.side_effect = revoke
        with self.assertRaises(FileNotFoundError):
            self.execute()
        self.assertEqual(self.worker.report()["games"]["used"], 2)
        self.assertFalse((self.root / "v2-approval.json").exists())
        self.assertFalse((self.folder / "child-receipt.json").exists())

    def test_preserve_existing_approval(self):
        permit = self.root / "v2-approval.json"
        permit.write_text("existing")
        with self.assertRaises(FileExistsError):
            self.execute()
        self.assertEqual(permit.read_text(), "existing")
        self.fit.assert_not_called()

    def test_missing_and_changed_parent(self):
        with self.assertRaises(FileNotFoundError):
            protocol.select(self.folder)
        (self.folder / "parent.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "changed evidence"):
            protocol.select(self.folder)
