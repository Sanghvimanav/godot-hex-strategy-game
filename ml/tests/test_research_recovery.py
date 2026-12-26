"""Interrupted local worker fixtures. No Arena process, scheduler or network."""
import json
import sys
import tempfile
import unittest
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
        for games in [[], ["g1", "g1"], ["g1", "g2", "g3"], ["../private", "g1"]]:
            with self.assertRaises(ValueError):
                self.restart().assign(self.experiment, first, "w1", games)
        self.restart().assign(self.experiment, first, "w1", ["g1", "g2"])
        self.restart().reconcile(self.experiment, first, set(), [])
        controller.stop("emergency")
        with self.assertRaises(ValueError):
            self.restart().retry(self.experiment, first, "Otherwise allowed")
