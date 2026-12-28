from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hex-strategy-game/tools"))

from research_controller import Controller
from research_resources import Admission, Conditions, Request


class WeeklyMeterTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.now = datetime(2026, 10, 2, 12, tzinfo=timezone.utc)
        self.reset = self.now + timedelta(hours=1)
        self.controller = Controller(self.root)
        self.book = Admission(self.root, clock=lambda: self.now,
                              probe=lambda: Conditions(True, False, True, True))
        self.request = Request("exp-defense-smoke", "exp-defense-smoke:1", 60, 2, 0)

    def read(self, used, reset=None):
        self.controller.record_meter(used, reset or self.reset, "synthetic reading", observed_at=self.now)
        self.now += timedelta(seconds=1)

    def test_reset_preserves_readings_and_daily_usage(self):
        self.read(80)
        self.book.reserve(self.request)
        self.book.finish(self.request.attempt, seconds=5, games=2)
        self.now = self.reset
        self.assertEqual(self.book.report()["weekly_meter"]["blocker"], "weekly_reading_due")
        self.read(1, self.reset + timedelta(days=7))
        self.assertEqual(self.book.report()["weekly_meter"]["status"], "current")
        self.assertEqual(self.book.report()["games"]["used"], 2)
        events = Controller(self.root).status()["events"]
        self.assertEqual([e["used"] for e in events if e["action"] == "meter"], [80, 1])

    def test_conflicts_cannot_lower_baseline_or_move_reset(self):
        self.read(80)
        for used, offset, blocker in (
            (81, 1, "weekly_reset_conflict"),
            (3, 0, "weekly_usage_decreased"),
            (70, 0, "weekly_usage_decreased"),
        ):
            self.read(used, self.reset + timedelta(hours=offset))
            self.assertEqual(self.book.check(self.request), blocker)
            with self.assertRaisesRegex(ValueError, blocker):
                self.book.reserve(self.request)
        self.assertEqual(self.book.report()["games"]["reserved"], 0)
        self.read(81)
        self.assertEqual(self.book.check(self.request), "weekly_usage_decreased")
        self.controller.record_meter(81, self.reset, "verified correction", observed_at=self.now, reconcile=True)
        self.book.reserve(self.request)
        self.now = self.reset
        self.read(1, self.reset + timedelta(days=6))
        self.assertEqual(self.book.poll(self.request.attempt), "weekly_reset_conflict")

    def test_owner_exception_only_covers_one_attempt_until_expiry(self):
        self.controller.queue(json.loads((ROOT / "docs/ai/research-plan.json").read_text()), "fixture")
        self.read(80)
        self.read(10)
        expires = self.now + timedelta(seconds=30)
        self.controller.approve_meter(self.request.attempt, expires, "synthetic owner decision", now=self.now)
        self.assertEqual(self.book.check(Request("other", self.request.attempt, 60, 2, 0)), "weekly_usage_decreased")
        self.assertIsNone(self.book.check(self.request))
        self.book.reserve(self.request)
        self.assertIsNone(self.book.poll(self.request.attempt))
        self.assertEqual(self.book.check(Request(self.request.experiment, "exp-defense-smoke:2", 60, 2, 0)),
                         "weekly_usage_decreased")
        self.now = expires
        self.assertEqual(self.book.poll(self.request.attempt), "weekly_usage_decreased")
        self.assertIsNone(self.book.report()["weekly_meter"]["exception"])
        self.book.finish(self.request.attempt, seconds=30, games=1, failed=True)
        with self.assertRaises(ValueError):
            self.controller.approve_meter(self.request.attempt, self.now + timedelta(seconds=20),
                                          "cannot reuse", now=self.now)

    def test_expired_or_superseded_approval_cannot_start_a_run(self):
        self.controller.queue(json.loads((ROOT / "docs/ai/research-plan.json").read_text()), "fixture")
        self.read(80)
        self.read(50, self.reset + timedelta(days=7))
        expires = self.now + timedelta(seconds=30)
        self.controller.approve_meter(self.request.attempt, expires, "fixture", now=self.now)
        self.now = expires
        with self.assertRaisesRegex(ValueError, "weekly_reset_conflict"):
            self.book.reserve(self.request)
        self.now -= timedelta(seconds=1)
        with self.assertRaisesRegex(ValueError, "weekly_reset_conflict"):
            self.book.reserve(self.request)
        self.now = expires
        self.controller.approve_meter(self.request.attempt, self.reset, "fixture", now=self.now)
        self.read(10)
        with self.assertRaisesRegex(ValueError, "weekly_usage_decreased"):
            self.book.reserve(self.request)

    def test_cli_reports_blocker_and_records_owner_scope(self):
        import subprocess

        def command(*args):
            result = subprocess.check_output([sys.executable, ROOT / "hex-strategy-game/tools/research_controller.py",
                                              "--root", self.root, *args, "--reason", "fixture"])
            return json.loads(result)

        command("queue", ROOT / "docs/ai/research-plan.json")
        reset = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        command("meter", "80", "--reset-at", reset)
        result = command("meter", "79", "--reset-at", reset)
        self.assertEqual(result["blocker"], "weekly_usage_decreased")
        result = command("approve-meter", self.request.attempt, "--expires-at", reset)
        self.assertEqual(result["exception"]["attempt_id"], self.request.attempt)

    def test_read_only_status_reports_all_blockers_without_pausing(self):
        from research_resources import resource_blockers
        self.read(7)
        self.read(6)
        snapshot = self.controller.read_snapshot()
        blockers = resource_blockers(snapshot, self.now, Conditions(True, True, True, False))
        self.assertCountEqual(blockers, ["weekly_usage_decreased", "unsafe_storage", "battery"])
        self.assertEqual(snapshot, self.controller.read_snapshot())
