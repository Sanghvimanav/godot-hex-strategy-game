import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hex-strategy-game/tools"))
from research_controller import Controller
from research_resources import Admission, Conditions, Request

AC = Conditions(True, False, True, True)
START = datetime(2026, 3, 7, 15, 30, tzinfo=timezone.utc)


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name) / "simulation"
        self.controller = Controller(self.root)

    def check(self, now=START, conditions=AC, start=START):
        return self.controller.schedule(now, simulation_start=start, conditions=conditions)

    def test_only_simulated_checks_run_and_duplicates_survive_rebuild(self):
        self.assertEqual(self.controller.schedule(START)["status"], "disabled")
        self.assertFalse(self.controller.history.exists())
        with self.assertRaises(ValueError):
            self.check()
        self.controller = Controller.new_simulation(self.root)
        self.controller.start("simulation")
        self.assertEqual(self.check()["status"], "checked")
        before = self.controller.rebuild()
        self.controller = Controller(self.root)
        self.assertEqual(self.check(START + timedelta(minutes=29))["status"], "unchanged")
        self.assertEqual(self.controller.status(), before)
        self.assertEqual(self.check(START + timedelta(minutes=30))["status"], "checked")

    def simulate(self):
        self.controller = Controller.new_simulation(self.root)
        self.controller.start("simulation")

    def test_clock_and_deadline_cannot_be_reset_or_bypassed_by_resume(self):
        self.simulate()
        with self.assertRaises(ValueError):
            self.check(START.replace(tzinfo=None))
        self.check()
        later = START + timedelta(hours=4)
        self.check(later)
        with self.assertRaises(ValueError):
            self.check(start=later, now=later)
        with self.assertRaises(ValueError):
            self.check()
        end = START + timedelta(days=7)
        admission = Admission(self.root, probe=lambda: AC, clock=lambda: end - timedelta(seconds=5))
        request = Request("trial", "trial:1", 10, 2, 0)
        self.assertEqual(admission.check(request), "campaign_expired")
        self.assertEqual(self.check(end)["status"], "expired")
        self.assertEqual(Controller(self.root).status()["mode"], "stopped")
        with self.assertRaises(ValueError):
            self.controller.resume("one more")
        with self.assertRaises(ValueError):
            self.controller.execute("trial")


    def test_daily_pacific_boundaries_sleep_and_final_weekly_throughput(self):
        for start, hours in ((START, 23), (datetime(2026, 10, 31, 14, 30, tzinfo=timezone.utc), 25)):
            self.root = self.root.parent / str(hours)
            self.simulate()
            self.assertEqual(self.check(start, start=start)["reports"], [])
            morning = start + timedelta(minutes=30)
            self.assertEqual([r["kind"] for r in self.check(morning, start=start)["reports"]], ["daily"])
            next_morning = morning + timedelta(hours=hours)
            before = next_morning - timedelta(minutes=1)
            reports = self.check(before, start=start)["reports"]
            self.assertEqual([r["kind"] for r in reports], ["nightly"])
            reports = self.check(next_morning, start=start)["reports"]
            self.assertEqual([r["kind"] for r in reports], ["daily"])
            final = self.check(start + timedelta(days=7), start=start)
            self.assertEqual([r["kind"] for r in final["reports"]], ["nightly", "daily", "weekly"])
            self.assertEqual(final["reports"][-1]["games"], 0)
            self.assertEqual(final["reports"][-1]["directions"], {})


    def test_completion_checks_coalesce_and_defer_review_on_battery_or_stop(self):
        self.simulate()
        self.check()
        admission = Admission(self.root, probe=lambda: AC, clock=lambda: START)
        admission.reserve(Request("trial", "trial:1", 90, 2, 0))
        self.check()
        admission.finish("trial:1", seconds=5, games=2)
        battery = Conditions(True, True, True, True)
        self.assertEqual(self.check(conditions=battery)["blocked"], "battery")
        self.controller.stop("manual stop")
        self.assertEqual(self.check()["blocked"], "stopped")
        self.controller.resume("resume simulation")
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(self.check, [START, START]))
        self.assertEqual([r["kind"] for result in results for r in result["reports"]], ["completion"])
        daily = self.check(START + timedelta(minutes=30))
        self.assertEqual(daily["reports"][0]["games"], 2)
        self.assertEqual(self.controller.status()["experiments"], {})


    def test_stale_or_exhausted_workers_report_once_without_retry(self):
        self.simulate()
        self.check()
        admission = Admission(self.root, probe=lambda: AC, clock=lambda: START)
        admission.reserve(Request("trial", "trial:1", 90, 10_000, 0))
        self.assertEqual(self.check()["blocked"], "daily_games")
        later = START + timedelta(hours=5)
        result = self.check(later)
        self.assertEqual(result["blocked"], "reconciliation_required")
        self.assertEqual(result["stale"], ["trial:1"])
        self.assertIn("blocker", [r["kind"] for r in result["reports"]])
        self.assertEqual(self.check(later)["reports"], [])
        admission.finish("trial:1", seconds=90, games=10_000, failed=True)
        result = self.check(later)
        self.assertEqual(result["blocked"], "daily_games")
        self.assertEqual(result["stale"], [])
        self.assertEqual(result["reports"][-1]["attempt"], "trial:1")
        self.assertEqual(admission.report()["games"]["remaining"], 0)


    def test_unacknowledged_report_and_delivery_failure_survive_restart(self):
        self.simulate()
        daily = self.check(START + timedelta(minutes=30))["reports"][0]
        self.controller = Controller(self.root)
        key = daily["id"]
        self.assertEqual(self.controller.rebuild()["pending"], {key: daily})
        self.controller.delivery(key, success=False)
        after = self.controller.status()
        self.assertEqual(after["delivery_failures"], [key])
        self.assertEqual(after["pending"], {key: daily})
        self.controller.delivery(key, success=True)
        done = self.controller.rebuild()
        self.assertFalse(done["delivery_failures"])
        self.assertFalse(done["pending"])
        self.controller.delivery(key, success=True)
        self.assertEqual(self.controller.status(), done)
        with self.assertRaises(ValueError):
            self.controller.delivery("unknown", success=True)


    def test_iteration_alerts_distinguish_qualification_and_danger_without_private_data(self):
        from research_schedule import iteration_alerts

        decision = dict(maturity="Validated", owner_review=True, blocks=[], evidence=["private"])
        event = dict(action="iteration", attempt_id="trial:1", decision=decision)
        alerts = iteration_alerts(event)
        self.assertEqual([r["kind"] for r in alerts], ["owner_decision"])
        decision.update(maturity="Promotion-ready", owner_review=False)
        self.assertEqual(iteration_alerts(event), [{"kind": "qualification", "attempt": "trial:1"}])
        decision.update(maturity="Experimental", blocks=["critical_tactical_failure", "daily_seconds"])
        self.assertEqual([r["kind"] for r in iteration_alerts(event)], ["regression", "blocker"])
        self.assertNotIn("private", json.dumps(iteration_alerts(event)))


    def test_nightly_review_flags_unverified_worker_and_preserves_attempt(self):
        from research_recovery import Recovery

        self.simulate()
        plan = json.loads((ROOT / "docs/ai/research-plan.json").read_text())
        experiment = plan["record"]["experiment_id"]
        attempt = experiment + ":1"
        self.controller.queue(plan, "fixture")
        Recovery(self.controller).assign(experiment, attempt, "offline", [f"g{i}" for i in range(16)])
        after_sleep = START + timedelta(days=1)
        result = self.check(after_sleep)
        self.assertEqual(result["blocked"], "reconciliation_required")
        self.assertEqual(result["reports"][0]["stale"], [attempt])
        self.assertEqual(self.controller.status()["experiments"][experiment]["attempt_id"], attempt)


    def test_partial_pacific_days_do_not_grant_an_eighth_daily_game_allowance(self):
        self.simulate()
        self.check()
        for day in range(7):
            now = START + timedelta(days=day)
            admission = Admission(self.root, probe=lambda: AC, clock=lambda: now)
            attempt = f"trial-{day}:1"
            admission.reserve(Request(f"trial-{day}", attempt, 90, 10_000, 0))
            admission.finish(attempt, seconds=60, games=10_000)
        now = START + timedelta(days=6, hours=20)
        self.assertEqual(admission.check(Request("extra", "extra:1", 30, 2, 0)), "campaign_games")
        self.assertEqual(self.check(now)["blocked"], "campaign_games")


    def test_cli_demonstrates_private_reports_without_a_real_queue(self):
        import subprocess

        script = ROOT / "hex-strategy-game/tools/research_schedule.py"
        run = subprocess.check_output([sys.executable, str(script), "demo"], cwd=self.root.parent)
        demo = json.loads(run)
        self.assertFalse(demo["enabled"])
        self.assertEqual(demo["status"], "expired")
        self.assertEqual({r["kind"] for r in demo["reports"]}, {
            "daily", "weekly", "nightly", "completion", "blocker", "owner_decision",
            "qualification", "regression"})
        self.assertEqual(list(self.root.parent.iterdir()), [])


    def test_real_iteration_event_alerts_once_and_informs_weekly_direction(self):
        sys.path.insert(0, str(ROOT / "ml/tests"))
        from test_research_iteration import Fixture, pair

        self.controller = Fixture.new_simulation(self.root)
        self.controller.runs = {}
        self.controller.start("Fixture")
        self.check()
        plans = pair()
        for plan in plans:
            self.controller.queue(plan, "Frozen comparison")
        review = self.controller.measure(plans)
        review["regression_review"] = "Failed"
        self.controller.iterate(review)
        alerts = self.check()["reports"]
        self.assertEqual([r["kind"] for r in alerts], ["regression"])
        self.assertEqual(alerts[0]["attempt"], "exp-trial-a:1")
        self.assertEqual(self.check()["reports"], [])
        weekly = self.check(START + timedelta(days=7))["reports"][-1]
        self.assertEqual(weekly["directions"], {"defense": {"rejected": 1, "next_action": "diagnose"}})

        from research_dashboard import Dashboard
        self.controller.rebuild()
        before = self.controller.history.read_bytes()
        snapshot = Dashboard(root=self.root).summary()
        self.assertEqual(snapshot["mode"], "stopped")
        self.assertEqual(snapshot["index"], "fresh")
        self.assertEqual({row["id"] for row in snapshot["experiments"]},
                         {plan["record"]["experiment_id"] for plan in plans})
        self.assertEqual(self.controller.history.read_bytes(), before)

    def test_admission_requires_a_frozen_window_before_any_reservation(self):
        self.simulate()
        ledger = Admission(self.root, probe=lambda: AC, clock=lambda: START)
        request = Request("trial", "trial:1", 90, 2, 0)
        with self.assertRaisesRegex(ValueError, "campaign_uninitialized"):
            ledger.reserve(request)
        self.check()
        ledger.reserve(request)

    def test_direct_execution_refuses_simulations_before_plan_lookup(self):
        from research_execution import execute
        self.simulate()
        with self.assertRaisesRegex(ValueError, "simulations"):
            execute(self.controller, "unknown", None, None)

    def test_orphan_and_closed_assignments_block_admission_and_completion_until_verified(self):
        from research_recovery import Recovery

        self.simulate()
        self.check()
        ledger = Admission(self.root, probe=lambda: AC, clock=lambda: START)
        request = Request("other", "other:1", 90, 2, 0)
        plan = json.loads((ROOT / "docs/ai/research-plan.json").read_text())
        experiment = plan["record"]["experiment_id"]
        attempt = experiment + ":1"
        self.controller.queue(plan, "fixture")
        ledger.reserve(Request(experiment, attempt, 90, 16, 0))
        recovery = Recovery(self.controller)
        games = [f"g{i}" for i in range(16)]
        recovery.assign(experiment, attempt, "offline", games)
        self.assertIsNone(ledger.check(request))
        ledger.finish(attempt, seconds=10, games=16)
        self.assertEqual(ledger.check(request), "reconciliation_required")
        with self.assertRaisesRegex(ValueError, "reconciliation_required"):
            ledger.reserve(request)
        result = self.check()
        self.assertEqual(result["stale"], [attempt])
        self.assertNotIn("completion", [r["kind"] for r in result["reports"]])
        recovery.reconcile(experiment, attempt, set(), [
            dict(game_id=g, outcome="draw", sha256="a"*64) for g in games])
        self.assertIsNone(ledger.check(request))
        self.assertEqual([r["kind"] for r in self.check()["reports"]], ["completion"])
