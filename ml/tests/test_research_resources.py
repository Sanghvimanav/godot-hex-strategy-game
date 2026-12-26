from datetime import datetime, timezone
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))

from research_resources import Admission, Conditions, Request


def idle():
    return Conditions(awake=True, on_battery=False, idle=True, storage_safe=True)


class ResourcesTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.now = datetime(2026, 12, 25, 22, tzinfo=timezone.utc)
        self.book = Admission(self.root, clock=lambda: self.now, probe=idle)

    def test_failed_worker_overrun_charges_actual_seconds_and_pauses(self):
        self.book.reserve(Request("exp-fixture", "fixture", 5, 2, 0))
        self.book.finish("fixture", seconds=7, games=1, failed=True, settle_overrun=True)
        restarted = Admission(self.root, clock=lambda: self.now, probe=idle)
        self.assertEqual(restarted.report()["seconds"], dict(used=7, reserved=0, remaining=21593))
        self.assertEqual(restarted.check(Request("other", "new", 5, 2, 0)), "paused")

    def test_probe_time_counts_towards_lease_and_midnight(self):
        from datetime import timedelta
        self.book.reserve(Request("a", "a", 1, 2, 0))

        def probe():
            self.now += timedelta(seconds=1)
            return idle()

        worker = Admission(self.root, clock=lambda: self.now, probe=probe)
        self.assertEqual(worker.poll("a"), "attempt_seconds")
        worker.finish("a", seconds=1, games=0)
        self.now = datetime(2026, 12, 26, 7, 59, 58, tzinfo=timezone.utc)
        with self.assertRaisesRegex(ValueError, "crosses_midnight"):
            worker.reserve(Request("b", "b", 1, 1, 0))

    def test_stuck_probe_times_out_and_pauses_without_reserving(self):
        from threading import Event
        release = Event()
        self.addCleanup(release.set)

        def probe():
            release.wait(2)
            return idle()

        worker = Admission(self.root, clock=lambda: self.now, probe=probe)
        with self.assertRaisesRegex(ValueError, "unverified_conditions"):
            worker.reserve(Request("a", "a", 60, 1, 0))
        self.assertEqual(self.book.report()["games"]["reserved"], 0)
        self.assertEqual(self.book.check(Request("b", "b", 60, 1, 0)), "paused")

    def test_emergency_stop_during_probe_wins_before_reservation(self):
        from research_controller import Controller

        def probe():
            Controller(self.root).stop("Emergency during probe")
            return idle()

        worker = Admission(self.root, clock=lambda: self.now, probe=probe)
        with self.assertRaisesRegex(ValueError, "stopped"):
            worker.reserve(Request("a", "a", 60, 1, 0))
        self.assertEqual(self.book.report()["games"]["reserved"], 0)
        self.assertEqual(self.book.check(Request("b", "b", 60, 1, 0)), "stopped")

    def test_preview_and_durable_reservation(self):
        request = Request("test", "worker1", seconds=90, games=10, incremental_usd=0)
        self.assertIsNone(self.book.check(request))
        self.assertEqual(self.book.report()["games"]["reserved"], 0)
        self.book.reserve(request)
        report = Admission(self.root, clock=lambda: self.now, probe=idle).report()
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
        book = Admission(self.root, clock=lambda: now, probe=idle)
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
            worker = Admission(self.root, clock=lambda: self.now, probe=idle)
            gate.wait(timeout=5)
            try:
                worker.reserve(Request(key, key, 60, 1, 0))
                return "accepted"
            except ValueError as error:
                return str(error)

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(compete, ("b", "c")), ["accepted", "concurrency"])
        self.assertEqual(self.book.report()["games"]["remaining"], 0)

    def test_emergency_stop_blocks_checks_and_preserves_accounting(self):
        from research_controller import Controller
        controller = Controller(self.root)
        self.book.reserve(Request("e", "a", 60, 30, 0))
        controller.stop("emergency")
        restarted = Admission(self.root, clock=lambda: self.now, probe=idle)
        next_worker = Request("e", "b", 60, 20, 0)
        self.assertEqual(restarted.check(next_worker), "stopped")
        with self.assertRaisesRegex(ValueError, "stopped"):
            restarted.reserve(next_worker)
        restarted.finish("a", seconds=20, games=2)
        controller.rebuild()
        self.assertEqual(self.book.report()["games"]["used"], 2)
        self.assertEqual(self.book.check(next_worker), "stopped")
        controller.resume("owner reviewed")
        self.assertIsNone(self.book.check(next_worker))

    def test_power_and_active_use_apply_to_existing_workers(self):
        conditions = Conditions(awake=True, on_battery=False, idle=True, storage_safe=True)
        book = Admission(self.root, clock=lambda: self.now, probe=lambda: conditions)
        book.reserve(Request("a", "a", 60, 4, 0))
        book.reserve(Request("a", "b", 60, 4, 0))
        another = Request("c", "c", 60, 4, 0)
        conditions = Conditions(True, False, False, True)
        self.assertIsNone(book.poll("a"))
        self.assertEqual(book.poll("b"), "active_use")
        self.assertEqual(book.check(another), "active_use")
        conditions = Conditions(True, True, True, True)
        self.assertEqual(book.poll("a"), "battery")
        self.assertEqual(book.check(another), "battery")
        conditions = Conditions(False, False, True, True)
        self.assertEqual(book.poll("a"), "sleep")
        self.assertEqual(book.check(another), "sleep")
        conditions = Conditions(True, False, True, True)
        self.assertIsNone(book.poll("a"))
        self.assertEqual(book.report()["seconds"]["reserved"], 120)

    def test_reported_games_cannot_be_refunded_after_restart_or_failure(self):
        self.book.reserve(Request("a", "a", 60, 10000, 0))
        self.assertEqual(self.book.poll("a", games=10000), "attempt_games")
        restarted = Admission(self.root, clock=lambda: self.now, probe=idle)
        with self.assertRaisesRegex(ValueError, "invalid_usage"):
            restarted.finish("a", seconds=1, games=0, failed=True)
        self.assertEqual(self.book.check(Request("b", "b", 60, 1, 0)), "paused")
        self.assertEqual(self.book.report()["games"]["remaining"], 0)
        restarted.finish("a", seconds=1, games=10000, failed=True)
        self.assertEqual(self.book.report()["games"]["used"], 10000)

    def test_sleep_never_extends_a_lease_or_refunds_unknown_usage(self):
        from datetime import timedelta
        self.book.reserve(Request("a", "a", 60, 10, 0))
        self.assertEqual(self.book.poll("a", games=10), "attempt_games")
        self.now += timedelta(minutes=5)
        self.assertEqual(self.book.poll("a", games=10), "attempt_seconds")
        self.assertEqual(self.book.report()["seconds"]["reserved"], 60)
        self.assertEqual(self.book.check(Request("b", "b", 1, 1, 0)), "reconciliation_required")
        self.book.finish("a", seconds=60, games=10)
        self.assertEqual(self.book.poll("a"), "not_reserved")

    def test_unsafe_storage_and_unknown_conditions_pause_until_explicit_resume(self):
        from research_controller import Controller
        for sample in (None, Conditions(True, False, True, False), Conditions(True, None, True, True)):
            request = Request("e", "a", 10, 3, 0)
            book = Admission(self.root, probe=lambda: sample, clock=lambda: self.now)
            with self.assertRaises(ValueError):
                book.reserve(request)
            self.assertEqual(self.book.check(request), "paused")
            Controller(self.root).resume("verified safe")
            self.assertIsNone(self.book.check(request))

    def test_infrastructure_failures_pause_until_review(self):
        from research_controller import Controller
        for i in range(3):
            self.book.reserve(Request("e", str(i), 60, 10, 0))
            self.book.finish(str(i), seconds=5, games=1, failed=True)
        request = Request("e", "next", 60, 1, 0)
        self.assertEqual(self.book.check(request), "paused")
        self.assertEqual(self.book.report()["seconds"]["used"], 15)
        Controller(self.root).resume("fixed")
        self.book.reserve(request)
        self.book.finish("next", seconds=1, games=0, failed=True)
        self.assertEqual(Controller(self.root).status()["mode"], "idle")

    def test_unverified_usage_keeps_reservation_and_pauses_admission(self):
        self.book.reserve(Request("a", "a", 60, 10, 0))
        with self.assertRaisesRegex(ValueError, "invalid_usage"):
            self.book.finish("a", seconds=61, games=0)
        self.assertEqual(self.book.check(Request("b", "b", 60, 10, 0)), "paused")
        self.assertEqual(self.book.report()["seconds"]["reserved"], 60)

    def test_untrusted_clock_cannot_reopen_daily_allowance(self):
        from datetime import timedelta
        self.book.reserve(Request("e", "a", 60, 4, 0))
        self.book.finish("a", seconds=30, games=3)
        self.now -= timedelta(days=1)
        with self.assertRaisesRegex(ValueError, "unverified_clock"):
            self.book.reserve(Request("e", "b", 60, 4, 0))
        self.now += timedelta(days=1)
        self.assertEqual(self.book.check(Request("e", "b", 60, 4, 0)), "paused")

    def test_ambiguous_attempt_history_denies_admission(self):
        from research_controller import Controller
        self.book.reserve(Request("e", "a", 60, 4, 0))
        self.book.finish("a", seconds=20, games=3)
        with Controller(self.root).locked_status() as status:
            status.append("finish", "conflicting settlement", attempt="a",
                          seconds=5, games=1, failed=False)
        with self.assertRaisesRegex(ValueError, "invalid_accounting"):
            self.book.reserve(Request("e", "b", 60, 4, 0))


class FailedArenaRecovery(unittest.TestCase):
    def test_acknowledgment_after_verified_absence_unlocks_only_other_work(self):
        self.check_retirement({"local"})

    def test_absence_before_later_usage_and_settlement_is_stale_after_restart(self):
        self.check_retirement(set())

    def check_retirement(self, initial_inventory):
        import json
        from research_controller import Controller
        from research_recovery import Recovery

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            controller = Controller(root)
            ledger = Admission(root, probe=idle, clock=lambda: datetime(2026, 12, 25, 22, tzinfo=timezone.utc))
            recovery = Recovery(controller)
            plan = json.loads((Path(__file__).resolve().parents[2] / "docs/ai/research-plan.json").read_text())
            exp = plan["record"]["experiment_id"]
            attempt = exp + ":1"
            controller.queue(plan, "fixture")
            controller.start("fixture")
            request = Request(exp, attempt, 900, 16, 0)
            other = Request("other", "other:1", 60, 1, 0)
            ledger.reserve(request)
            games = [f"g{i}" for i in range(16)]
            recovery.assign(exp, attempt, "local", games)
            receipt = dict(game_id="g0", outcome="win", sha256="a" * 64)
            recovery.reconcile(exp, attempt, initial_inventory, [receipt])
            ledger.poll(attempt, games=2)
            ledger.finish(attempt, seconds=7, games=2, failed=True)
            recovery = Recovery(Controller(root))
            with self.assertRaises(ValueError):
                recovery.acknowledge_failure(exp, attempt, games[1:], "Review")
            recovery.reconcile(exp, attempt, set(), [receipt])
            self.assertEqual(ledger.check(other), "reconciliation_required")
            with self.assertRaises(ValueError):
                recovery.acknowledge_failure(exp, attempt, games[2:], "Review")
            recovery.acknowledge_failure(exp, attempt, games[1:], "Worker reaped, all missing IDs reviewed")
            self.assertIsNone(ledger.check(other))
            self.assertEqual(ledger.check(request), "duplicate_attempt")
            self.assertEqual(ledger.check(Request(exp, exp + ":2", 30, 1, 0)), "failed_attempt_closed")
            self.assertEqual(ledger.report()["games"]["used"], 2)
            snapshot = Recovery(Controller(root)).reconcile(exp, attempt, set(), [receipt])
            self.assertEqual(snapshot["pending"], games[1:])
            self.assertEqual(snapshot["results"], {"g0": receipt})
            recovery.reconcile(exp, attempt, {"local"}, [])
            self.assertEqual(ledger.check(other), "reconciliation_required")
