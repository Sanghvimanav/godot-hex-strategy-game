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
