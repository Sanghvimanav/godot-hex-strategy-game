from datetime import datetime, timezone
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))

from research_resources import Admission, Request


class ResourcesTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.now = datetime(2026, 12, 25, 22, tzinfo=timezone.utc)
        self.book = Admission(self.root, clock=lambda: self.now)

    def test_preview_and_durable_reservation(self):
        request = Request("test", "worker1", seconds=90, games=10, incremental_usd=0)
        self.assertIsNone(self.book.check(request))
        self.assertEqual(self.book.report()["games"]["reserved"], 0)
        self.book.reserve(request)
        report = Admission(self.root, clock=lambda: self.now).report()
        self.assertEqual(report["games"], dict(used=0, reserved=10, remaining=9990))
        self.assertEqual(report["seconds"], dict(used=0, reserved=90, remaining=21510))

    def test_unverifiable_requests_cannot_reserve(self):
        for seconds, games, cost in [(0, 1, 0), (20, -1, 0), (20, True, 0), (10, 2, None),
                                      (10, 1, False), (1, 10, 0.01), (1, 10, -1)]:
            request = Request("e", "worker", seconds, games, cost)
            self.assertIsNotNone(self.book.check(request))
            with self.assertRaises(ValueError):
                self.book.reserve(request)
        self.assertEqual(self.book.report()["games"]["remaining"], 10000)

    def test_failed_attempts_and_parallel_workers_share_the_experiment_hour(self):
        self.book.reserve(Request("e", "a", 1800, 500, 0))
        self.book.reserve(Request("e", "b", 1800, 500, 0))
        self.assertEqual(self.book.check(Request("e", "c", 1, 1, 0)), "experiment_seconds")
        self.book.finish("a", seconds=1200, games=10, failed=True)
        self.assertEqual(self.book.check(Request("e", "a", 1, 1, 0)), "duplicate_attempt")
        self.assertEqual(self.book.check(Request("e", "c", 601, 1, 0)), "experiment_seconds")
        self.book.reserve(Request("e", "c", 600, 1, 0))
        self.assertEqual(self.book.report()["seconds"], dict(used=1200, reserved=2400, remaining=18000))
        self.assertEqual(self.book.report()["games"], dict(used=10, reserved=501, remaining=9489))

    def test_daily_limits_and_unsettled_rollover(self):
        now = datetime(2026, 12, 25, 22, tzinfo=timezone.utc)
        book = Admission(self.root, clock=lambda: now)
        for i in range(6):
            book.reserve(Request(str(i), str(i), 3600, 1, 0))
            book.finish(str(i), seconds=3600, games=1)
        self.assertEqual(book.check(Request("x", "x", 1, 1, 0)), "daily_seconds")
        now = datetime(2026, 12, 26, 6, tzinfo=timezone.utc)
        self.assertEqual(book.report()["seconds"]["remaining"], 0)
        now = datetime(2026, 12, 26, 8, tzinfo=timezone.utc)
        self.assertEqual(book.report()["seconds"]["remaining"], 21600)
        self.assertEqual(book.check(Request("1", "other", 1, 1, 0)), "experiment_seconds")
        book.reserve(Request("a", "a", 1, 10000, 0))
        self.assertEqual(book.check(Request("x", "x", 1, 1, 0)), "daily_games")
        now = datetime(2026, 12, 27, 8, tzinfo=timezone.utc)
        self.assertEqual(book.check(Request("x", "x", 1, 1, 0)), "reconciliation_required")
        book.finish("a", seconds=1, games=200)
        self.assertEqual(book.report()["games"]["remaining"], 10000)

    def test_workers_race_for_last_slot(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        gate = Barrier(2)
        self.book.reserve(Request("a", "a", 60, 9999, 0))

        def compete(key):
            worker = Admission(self.root, clock=lambda: self.now)
            gate.wait(timeout=5)
            try:
                worker.reserve(Request(key, key, 60, 1, 0))
                return "accepted"
            except ValueError as error:
                return str(error)

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(compete, ("b", "c")), ["accepted", "concurrency"])
        self.assertEqual(self.book.report()["games"]["remaining"], 0)
