"""Public pilot preview and audit. No real execution or schedule."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))
from research_controller import Controller
import research_pilot as pilot


class PilotTests(unittest.TestCase):
    def test_dry_run_freezes_matched_smoke_without_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "private"
            plans = pilot.preview(Controller(root))
            self.assertFalse(root.exists())
            self.assertEqual([p["budget"]["games"] for p in plans], [2, 16, 16])
            controller = Controller(root)
            for plan in plans:
                controller.queue(plan, "fixture only")
            self.assertEqual(len(controller.status()["experiments"]), 3)

    def test_reply_diversity_requires_four_reply_slots(self):
        for plan in pilot.preview(Controller(Path("unused"))):
            seats, _ = pilot.match(plan)
            self.assertEqual([s["replies"] for s in seats.values()], [4, 4])

    def test_restart_cannot_expand_pilot_allocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            controller = Controller(root)
            plans = pilot.preview(controller)
            for plan in plans:
                controller.queue(plan, "fixture")
            self.assertEqual(pilot.allocation(Controller(root)), (34, 1560))
            plan = plans[1]
            plan["record"]["experiment_id"] = "exp-unapproved-arm"
            controller.queue(plan, "unexpected additional work")
            with self.assertRaises(ValueError):
                pilot.allocation(Controller(root))

    def test_followup_is_linked_and_recalibrated_from_completed_pair(self):
        predecessor = dict(outcome="inconclusive", link="exp-p140-trial-distinct-threats:1")
        plans = pilot.preview(Controller(Path("unused")), predecessor)
        self.assertEqual(plans[1]["iteration"]["predecessor"], predecessor["link"])
        self.assertEqual([p["seconds_per_game"] for p in plans], [4, 4])
