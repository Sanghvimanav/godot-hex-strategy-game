"""Interrupted local worker fixtures. No Arena process, scheduler or network."""
import hashlib
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hex-strategy-game/tools"))
from research_recovery import Recovery
from research_controller import Controller


class InterruptedWorker(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.plan = json.loads((ROOT / "docs/ai/research-plan.json").read_text())
        self.plan["budget"]["games"] = 2
        self.plan["stop_points"] = [2]
        self.plan["allow_retry"] = True
        self.experiment = self.plan["record"]["experiment_id"]

    def interrupt(self):
        controller = Controller(self.root)
        queued = controller.queue(self.plan, "fixture")
        first = queued["experiments"][self.experiment]["attempt_id"]
        controller.start("begin fixture")
        Recovery(controller).assign(self.experiment, first, "worker-1", ["g1", "g2"])
        return first

    def restart(self):
        return Recovery(Controller(self.root))

    def test_returning_worker_cancels_retry_until_absence_is_reconfirmed(self):
        first = self.interrupt()
        self.restart().reconcile(self.experiment, first, set(), [])
        self.restart().reconcile(self.experiment, first, {"worker-1"}, [])
        with self.assertRaises(ValueError):
            self.restart().retry(self.experiment, first, "Stale observation")
        self.restart().reconcile(self.experiment, first, set(), [])
        retry = self.restart().retry(self.experiment, first, "Lost again")
        self.assertEqual(retry["pending"], ["g1", "g2"])

    def test_restart_twice_after_first_game(self):
        first = self.interrupt()
        receipt = {"game_id": "g1", "outcome": "draw", "sha256": "a" * 64}
        summary = self.restart().reconcile(self.experiment, first, set(), [receipt, receipt])
        self.assertEqual(summary["abandoned"], {first: "worker-1"})
        self.assertEqual(summary["results"], {"g1": receipt})
        self.assertEqual(summary["pending"], ["g2"])
        self.assertEqual(summary["attempt_id"], first)
        before = Controller(self.root).status()
        self.assertEqual(self.restart().reconcile(self.experiment, first, set(), [receipt]), summary)
        self.assertEqual(Controller(self.root).rebuild(), before)

    def test_only_an_explicit_decision_can_reassign_remaining_games(self):
        first = self.interrupt()
        receipt = {"game_id": "g1", "outcome": "draw", "sha256": "a" * 64}
        second_game = {"game_id": "g2", "outcome": "win", "sha256": "b" * 64}
        active = self.restart().reconcile(self.experiment, first, {"worker-1"}, [receipt])
        self.assertEqual(active["pending"], ["g2"])
        self.assertFalse(active["abandoned"])
        with self.assertRaises(ValueError):
            self.restart().retry(self.experiment, first, "Still active")
        self.restart().reconcile(self.experiment, first, set(), [])
        with self.assertRaises(ValueError):
            self.restart().assign(self.experiment, first, "worker-2", ["g2"])
        retry = self.restart().retry(self.experiment, first, "Interrupted by sleep")
        second = retry["attempt_id"]
        self.assertNotEqual(first, second)
        self.assertEqual(Controller(self.root).status()["events"][-1]["reason"], "Interrupted by sleep")
        with self.assertRaises(ValueError):
            self.restart().assign(self.experiment, second, "worker-2", ["g1", "g2"])
        self.restart().assign(self.experiment, second, "worker-2", ["g2"])
        stale = self.restart().reconcile(self.experiment, first, set(), [second_game])
        self.assertEqual(stale["pending"], ["g2"])
        done = self.restart().reconcile(self.experiment, second, set(), [second_game])
        self.assertEqual(done["results"], {"g1": receipt, "g2": second_game})
        self.assertEqual(done["abandoned"], {first: "worker-1"})
        self.assertEqual(done["pending"], [])
        with self.assertRaises(ValueError):
            self.restart().retry(self.experiment, second, "Already done")

    def test_reconcile_after_stop_but_do_not_restart_or_bypass_no_retry(self):
        self.plan["allow_retry"] = False
        first = self.interrupt()
        Controller(self.root).stop("Emergency")
        self.restart().reconcile(self.experiment, first, set(), [])
        with self.assertRaises(ValueError):
            self.restart().retry(self.experiment, first, "Stopped")
        Controller(self.root).resume("Owner resumed")
        with self.assertRaises(ValueError):
            self.restart().retry(self.experiment, first, "Forbidden by plan")
        self.assertEqual(Controller(self.root).status()["experiments"][self.experiment]["attempt_id"], first)

    def test_conflicting_or_unrecognized_receipts_do_not_replace_evidence(self):
        first = self.interrupt()
        receipt = {"game_id": "g1", "outcome": "draw", "sha256": "a" * 64}
        self.restart().reconcile(self.experiment, first, {"worker-1"}, [receipt])
        before = Controller(self.root).status()
        for invalid in [dict(receipt, outcome="loss"), dict(receipt, game_id="g3"),
                        dict(receipt, game_id="g2", sha256="invalid"), dict(receipt, trace="private")]:
            with self.assertRaises(ValueError):
                self.restart().reconcile(self.experiment, first, set(), [invalid])
        self.assertEqual(Controller(self.root).status(), before)
        self.restart().reconcile(self.experiment, first, set(), [])
        late = dict(receipt, game_id="g2")
        done = self.restart().reconcile(self.experiment, first, set(), [late])
        self.assertFalse(done["pending"])
        with self.assertRaises(ValueError):
            self.restart().retry(self.experiment, first, "All games recovered")

    def test_assignment_requires_running_controller_and_unique_bounded_ids(self):
        controller = Controller(self.root)
        item = controller.queue(self.plan, "fixture")["experiments"][self.experiment]
        first = item["attempt_id"]
        with self.assertRaises(ValueError):
            self.restart().assign(self.experiment, first, "w1", ["g1", "g2"])
        controller.start("fixture")
        for games in [[], ["g1"], ["g1", "g1"], ["g1", "g2", "g3"], ["../private", "g1"]]:
            with self.assertRaises(ValueError):
                self.restart().assign(self.experiment, first, "w1", games)
        self.restart().assign(self.experiment, first, "w1", ["g1", "g2"])
        self.restart().reconcile(self.experiment, first, set(), [])
        controller.stop("emergency")
        with self.assertRaises(ValueError):
            self.restart().retry(self.experiment, first, "Otherwise allowed")

    def test_journal_rejects_unlinked_release_and_checkpoint_reclassification(self):
        first = self.interrupt()
        digest = hashlib.sha256(b"trace").hexdigest()
        checkpoint = hashlib.sha256(b"checkpoint").hexdigest()
        self.restart().register(self.experiment, first, digest, "trace")
        self.restart().register(self.experiment, first, checkpoint, "retained_checkpoint")
        controller = Controller(self.root)
        controller.link_evidence(self.experiment, first, "manifest.json", "Consolidated")
        release = {"kind": "released", "source": first, "sha256": digest}
        with self.assertRaises(ValueError):
            with controller.locked_status() as state:
                state.record_recovery(self.experiment, first, "Premature", dict(release, manifest="manifest.json"))
        games = [{"game_id": game, "outcome": "draw", "sha256": "a" * 64} for game in ("g1", "g2")]
        self.restart().reconcile(self.experiment, first, set(), games)
        before = controller.status()
        for data in (release, dict(release, manifest="unlinked"),
                     dict(release, sha256=checkpoint, manifest="manifest.json"),
                     dict(release, kind="expired"),
                     {"kind": "artifact", "sha256": checkpoint, "class": "trace"}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                with controller.locked_status() as state:
                    state.record_recovery(self.experiment, first, "Invalid", data)
        self.assertEqual(controller.status(), before)

    def test_legacy_release_without_manifest_cannot_delete_trace(self):
        first = self.interrupt()
        digest = hashlib.sha256(b"trace").hexdigest()
        path = self.root / "artifacts" / first / digest
        path.parent.mkdir(parents=True)
        path.write_bytes(b"trace")
        self.restart().register(self.experiment, first, digest, "trace")
        games = [{"game_id": game, "outcome": "draw", "sha256": "a" * 64} for game in ("g1", "g2")]
        self.restart().reconcile(self.experiment, first, set(), games)
        controller = Controller(self.root)
        controller.link_evidence(self.experiment, first, "manifest.json", "Consolidated")
        self.restart().release(self.experiment, first, digest, "manifest.json")
        # Older writers could persist a checksummed release without an attestation.
        journal = self.root / "queue.json"
        legacy = json.loads(journal.read_text())
        del legacy["events"][-1]["data"]["manifest"]
        legacy["sha256"] = hashlib.sha256(json.dumps(legacy["events"], sort_keys=True).encode()).hexdigest()
        journal.write_text(json.dumps(legacy))
        with self.assertRaises(ValueError):
            self.restart().expire(self.experiment, datetime.now(timezone.utc) + timedelta(days=31))
        self.assertEqual(path.read_bytes(), b"trace")

    def test_expiry_preserves_outstanding_evidence_important_traces_and_retained_checkpoints(self):
        first = self.interrupt()
        now = datetime.now(timezone.utc)
        folder = self.root / "artifacts" / first
        folder.mkdir(parents=True)
        files = {}
        for kind in ["trace", "important", "retained_checkpoint"]:
            digest = hashlib.sha256(kind.encode()).hexdigest()
            files[kind] = folder / digest
            files[kind].write_text(kind)
            self.restart().register(self.experiment, first, digest, kind)
        later = now + timedelta(days=31)
        self.restart().reconcile(self.experiment, first, set(), [])
        self.restart().expire(self.experiment, later)
        self.assertTrue(files["trace"].exists())
        games = [{"game_id": game, "outcome": "draw", "sha256": "a" * 64} for game in ("g1", "g2")]
        self.restart().reconcile(self.experiment, first, set(), games)
        self.restart().expire(self.experiment, later)
        self.assertTrue(files["trace"].exists())
        Controller(self.root).link_evidence(self.experiment, first, "manifest.json", "Consolidated")
        self.restart().expire(self.experiment, later)
        self.assertTrue(files["trace"].exists())
        for kind in ["important", "retained_checkpoint"]:
            with self.assertRaises(ValueError):
                self.restart().release(self.experiment, first, files[kind].name, "manifest.json")
        with self.assertRaises(ValueError):
            self.restart().release(self.experiment, first, files["trace"].name, "unlinked.json")
        self.restart().release(self.experiment, first, files["trace"].name, "manifest.json")
        self.restart().expire(self.experiment, now + timedelta(days=29))
        self.assertTrue(files["trace"].exists())
        report = self.restart().expire(self.experiment, later)
        self.assertFalse(files["trace"].exists())
        self.assertEqual(report[first][files["trace"].name], "expired")
        for kind in ["important", "retained_checkpoint"]:
            self.assertEqual(files[kind].read_text(), kind)
        history = Controller(self.root).status()
        self.assertEqual(self.restart().expire(self.experiment, later), report)
        self.assertEqual(Controller(self.root).rebuild(), history)

    def test_report_missing_corrupt_and_unsafe_artifacts_without_erasing_them(self):
        first = self.interrupt()
        folder = self.root / "artifacts" / first
        folder.mkdir(parents=True)
        missing, corrupt, alias = ["a" * 64, "b" * 64, "c" * 64]
        (folder / corrupt).write_text("changed")
        (folder / alias).symlink_to(folder / corrupt)
        for digest in [missing, corrupt, alias]:
            self.restart().register(self.experiment, first, digest, "trace")
        games = [{"game_id": game, "outcome": "draw", "sha256": "a" * 64} for game in ("g1", "g2")]
        self.restart().reconcile(self.experiment, first, set(), games)
        Controller(self.root).link_evidence(self.experiment, first, "manifest.json", "Consolidated")
        later = datetime.now(timezone.utc) + timedelta(days=31)
        self.assertEqual(self.restart().expire(self.experiment, later)[first], {
            missing: "missing", corrupt: "corrupt", alias: "unsafe",
        })
        self.assertEqual((folder / corrupt).read_text(), "changed")
        self.assertTrue((folder / alias).is_symlink())
