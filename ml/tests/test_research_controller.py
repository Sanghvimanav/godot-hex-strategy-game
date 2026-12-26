import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "hex-strategy-game/tools"
EXAMPLE = ROOT / "docs/ai/research-plan.json"
sys.path.insert(0, str(TOOLS))
from research_controller import Controller


class ResearchControllerTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.controller = Controller(self.root)
        self.plan = json.loads(EXAMPLE.read_text())
        self.identity = self.plan["record"]["experiment_id"]

    def test_restarting_and_requeuing_preserves_one_frozen_attempt(self):
        initial = self.controller.queue(self.plan, "Defense review")
        restarted = Controller(self.root)
        self.assertEqual(restarted.queue(self.plan, "Network retry"), initial)
        self.assertEqual(restarted.status()["experiments"], {
            self.identity: {"plan": self.plan, "attempt_id": self.identity + ":1", "evidence": []}
        })
        self.assertEqual([event["reason"] for event in initial["events"]], ["Defense review"])

    def test_emergency_stop_blocks_restart_and_retry_until_explicit_resume(self):
        self.plan["allow_retry"] = True
        self.controller.queue(self.plan, "Review")
        self.controller.start("Start review")
        self.controller.pause("Lunch")
        self.controller.stop("Battery")
        restarted = Controller(self.root)
        with self.assertRaises(ValueError):
            restarted.start("Scheduled")
        with restarted.locked_status() as state:
            state.pause("Unsafe")
            self.assertEqual(state["mode"], "stopped")
            attempt = self.identity + ":1"
            state.record_recovery(self.identity, attempt, "Lost worker", {"kind": "interrupted"})
            with self.assertRaises(ValueError):
                state.record_recovery(self.identity, attempt, "Retry", {"kind": "retry"}, retry=True)
        self.assertEqual(restarted.resume("Power restored")["mode"], "running")
        with restarted.locked_status() as state:
            state.record_recovery(self.identity, attempt, "Retry", {"kind": "retry"}, retry=True)
        self.assertEqual(restarted.status()["experiments"][self.identity]["attempt_id"], self.identity + ":2")

    def test_rebuild_and_restart_preserve_evidence_and_pending_work(self):
        self.controller.queue(self.plan, "Review")
        attempt = self.identity + ":1"
        before = self.controller.link_evidence(self.identity, attempt, "manifest.json", "Archive")
        restarted = Controller(self.root)
        self.assertEqual(restarted.link_evidence(self.identity, attempt, "manifest.json", "Replay"), before)
        self.assertEqual(restarted.rebuild(), before)
        (self.root / "queue.sqlite").write_text("broken")
        self.assertEqual(restarted.rebuild(), before)
        self.assertEqual(before["experiments"][self.identity]["evidence"], ["manifest.json"])
        with self.assertRaises(ValueError):
            restarted.link_evidence(self.identity, self.identity + ":8", "missing.json", "Stale")

    def test_interrupted_reservation_and_corrupt_history_fail_closed(self):
        with self.controller.locked_status() as state:
            state.append("reserve", "Fixture", reservation_id="r1")
        with self.assertRaises(InterruptedError):
            with self.controller.locked_status() as state:
                state.append("finish", "Interrupted", reservation_id="r1")
                raise InterruptedError
        restarted = Controller(self.root)
        self.assertEqual([event["action"] for event in restarted.status()["events"]], ["reserve"])
        history = self.root / "queue.json"
        history.write_text(history.read_text().replace("r1", "r2"))
        with self.assertRaises(ValueError):
            restarted.status()
        history.unlink()
        with self.assertRaises(ValueError):
            restarted.start("Recover")
