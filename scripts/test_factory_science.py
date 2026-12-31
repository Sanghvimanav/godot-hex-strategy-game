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
        self.enterContext(patch.object(science.subprocess, "run"))
        self.enterContext(patch.object(science, "publish"))
        self.enterContext(patch.object(science, "run"))
        self.fit = self.enterContext(patch.object(science, "fit"))
        history = dict(practice=[], reserved=[], comparison=[], rehearsal=[], calibration=[])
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
            traces = {}
            pools = record["frozen_conditions"]["protocol"]["pools"]
            for seed in pools["train"] + pools["held"]:
                for mode in ("play", "replay"):
                    target = folder / f"{seed}-{mode}"
                    target.mkdir()
                    science.write(target / "result.json", {"verified": True})
                traces[str(seed)] = science.digest(science.encode({"verified": True}))
            stats = dict(unique=16, changed=2, caps=0, traces=traces,
                         parent=[1, 1], child=[1, 1], decision="stop")
            science.write(folder / "metrics.json", stats)
            return science.encode(dict(metrics_sha256=science.digest(science.encode(stats))))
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

    def test_metrics_tampering_fails_before_successful_settlement(self):
        science.write(self.folder / "metrics.json", {})
        self.fit.return_value = science.encode(dict(metrics_sha256="0"*64))
        with self.assertRaisesRegex(ValueError, "changed metrics"):
            self.execute()
        self.assertTrue(self.worker.controller.read_snapshot()["events"][-1]["failed"])
        self.assertFalse((self.folder / "child-receipt.json").exists())

    def test_reopened_or_edited_prior_measurement_stops_admission(self):
        from factory_science import factory
        self.enterContext(patch.object(science, "git", side_effect=[
            "", "https://github.com/" + factory.PROJECT + ".git", "a"*40]*2))
        for ticket in [dict(state="OPEN"), dict(state="CLOSED", stateReason="COMPLETED",
                       number=321, title="edited", body="changed")]:
            with patch.object(factory, "gh", side_effect=["a"*40, ticket]):
                with self.assertRaisesRegex(ValueError, "previous measurement"):
                    science.admission(self.worker)


class SearchSignal(unittest.TestCase):
    def test_disagreements_and_independent_decoding(self):
        from science_fit import coverage, joint_scores, team_digest
        prior, target = [{"unit_id": 1, "x": 1}], [{"unit_id": 1, "x": 2}]
        rows = [dict(state=dict(observer_group=side), inputs={}, turn=turn,
                     labels=dict(parent_plan=team_digest(prior), proposal=dict(
                         selected_rank=0, plans=[dict(actions=target)])))
                for turn in (1, 2) for side in ("terran", "zerg")]
        with self.assertRaisesRegex(ValueError, "insufficient"):
            coverage(rows[:-1], 2)
        self.assertEqual(coverage(rows, 2), dict(terran=2, zerg=2))
        def independent(state, inputs, turn):
            self.assertEqual(set(state), {"observer_group"})
            self.assertEqual(inputs, {})
            return target
        with self.assertRaisesRegex(ValueError, "parent decoder"):
            joint_scores(rows, independent, parent=True)
        self.assertEqual(joint_scores(rows, independent, parent=False), dict(terran=2, zerg=2))

    def test_aggregate_or_conditional_gain_cannot_mask_regression(self):
        from science_fit import decision
        baseline = dict(nll=2, joint=dict(terran=2, zerg=1))
        improved = dict(nll=1, joint=dict(terran=3, zerg=2))
        stats = dict(parent=[baseline, baseline], child=[improved, improved])
        self.assertEqual(decision(stats), "propose paired evaluation")
        for failed in (dict(nll=2), dict(joint=dict(terran=10, zerg=0)), dict(joint=baseline["joint"])):
            stats["child"][1] = improved | failed
            self.assertEqual(decision(stats), "stop")
