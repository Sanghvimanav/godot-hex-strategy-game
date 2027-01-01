"""Only temporary synthetic research roots, never a running controller."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "hex-strategy-game/tools"
sys.path.insert(0, str(TOOLS))
from research_controller import Controller
from research_dashboard import Dashboard


class StatusTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.controller = Controller(self.root)
        self.plan = json.loads((ROOT / "docs/ai/research-plan.json").read_text())

    def status(self, *args):
        return subprocess.run([sys.executable, str(TOOLS / "research_controller.py"),
                               "--root", str(self.root), "status", *args],
                              text=True, capture_output=True)

    def test_status_never_initializes_an_empty_root(self):
        self.assertEqual(self.controller.status()["events"], [])
        self.assertNotEqual(self.status().returncode, 0)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_overview_is_redacted_and_stopped_even_with_a_stale_index(self):
        self.controller.queue(self.plan, "PRIVATE")
        self.controller.rebuild()
        self.controller.stop("PRIVATE")
        before = {p: p.read_bytes() for p in self.root.iterdir()}
        result = self.status("--overview")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["controller"], "stopped")
        self.assertEqual(data["index"], "stale")
        self.assertEqual(data["campaign"], "inactive")
        self.assertEqual(data["check_ins"], "disabled")
        self.assertEqual(data["champion"], "balanced")
        self.assertEqual(data["pending_games"], 16)
        self.assertEqual(data["last_verified_run"], "unknown")
        self.assertEqual(data["resources"]["seconds"]["remaining"], 21600)
        self.assertRegex(data["integration_revision"], "^[0-9a-f]{40}$")
        self.assertIsNotNone(datetime.fromisoformat(data["as_of"]).utcoffset())
        self.assertNotIn("PRIVATE", result.stdout)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.iterdir()})

    def test_operator_context_is_scoped_to_revision_and_time(self):
        self.controller.queue(self.plan, "PRIVATE")
        dashboard = Dashboard(root=self.root)
        path = self.root / "operations.json"

        def check_views(expected_context, expected_scope, expected_check_ins):
            before = {p: p.read_bytes() for p in self.root.iterdir()}
            result = self.status("--overview")
            self.assertEqual(result.returncode, 0, result.stderr)
            overview = json.loads(result.stdout)
            summary = dashboard.summary()
            self.assertNotIn("PRIVATE", result.stdout)
            self.assertNotIn("PRIVATE", json.dumps(summary))
            self.assertEqual(before, {p: p.read_bytes() for p in self.root.iterdir()})
            for name, view in (("overview", overview), ("dashboard", summary["operations"])):
                with self.subTest(view=name):
                    self.assertEqual(view["operator_context"], expected_context)
                    self.assertEqual(view["approval_scope"], expected_scope)
                    self.assertEqual(view["check_ins"], expected_check_ins)
            return summary["operations"]

        data = check_views("unknown", "unknown", "disabled")
        self.assertEqual(data["retained_challengers"], "unknown")
        context = dict(version=1, observed_at=data["as_of"], integration_revision=data["integration_revision"],
                       retained_challengers=["defense-v1"], unanswered_questions=["command-defense"],
                       check_ins="paused", approval_scope="review_only", notes="PRIVATE")
        path.write_text(json.dumps(context))
        current = check_views("current", "review_only", "paused")
        self.assertEqual(current["retained_challengers"], ["defense-v1"])
        self.assertEqual(current["unanswered_questions"], ["command-defense"])
        for version in (True, 1.0):
            with self.subTest(version=version):
                path.write_text(json.dumps(dict(context, version=version)))
                check_views("unknown", "unknown", "unknown")
        for change in (dict(integration_revision="0"*40),
                       dict(observed_at=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat())):
            path.write_text(json.dumps(dict(context, **change)))
            check_views("stale", "unknown", "unknown")
        path.unlink()
        path.symlink_to(self.root / "queue.json")
        self.assertEqual(dashboard.summary()["operations"]["operator_context"], "unknown")

    def test_saved_supervised_report_and_recovery_preview_are_bound_to_the_queue(self):
        from ml.tests.test_research_iteration import pair
        from research_execution import match
        from research_recovery import Recovery
        plan = pair()[0]
        games = list(match(plan)[1])
        self.controller.queue(plan, "PRIVATE")
        exp = plan["record"]["experiment_id"]
        self.controller.start("PRIVATE")
        recovery = Recovery(self.controller)
        recovery.assign(exp, exp+":1", "sample", games)
        recovery.reconcile(exp, exp+":1", {"sample"}, [dict(game_id=games[0], outcome="draw", sha256="a"*64)])
        sha = json.loads((self.root / "queue.json").read_text())["sha256"]
        arm = dict(experiment_id=exp, attempt_id=exp+":1", completed=games[:1],
                   missing=[], active=[], uncertain=games[1:], unstarted=[], approval_sha256="PRIVATE")
        dashboard = Dashboard(root=self.root)
        revision = dashboard.summary()["operations"]["integration_revision"]
        inventory = self.root / "recovery-preview.json"
        preview = dict(journal_sha256=sha, arms=[arm], integration_revision=revision)
        inventory.write_text(json.dumps(preview))
        data = dashboard.summary()["operations"]
        self.assertEqual(data["recovery"]["uncertain"], 15)
        self.assertEqual(data["recovery"]["unstarted"], 0)
        self.assertEqual(data["last_verified_run"], "unknown")
        for claimed in (dict(arm, active=[1] + games[2:], uncertain=[]),
                        dict(arm, active=games[1:], uncertain=[]),
                        dict(arm, uncertain=["wrong"] + games[2:])):
            inventory.write_text(json.dumps(dict(preview, arms=[claimed])))
            self.assertEqual(dashboard.summary()["operations"]["recovery"], "unknown")
        inventory.write_text(json.dumps(dict(preview, integration_revision="0"*40)))
        self.assertEqual(dashboard.summary()["operations"]["recovery"], "stale")
        report = self.root / "supervised-report.json"
        partial = dict(arm, verified=1, expected=16, complete=False, outcomes={games[0]: "draw"})
        report.write_text(json.dumps(dict(journal=sha, arms=[partial], plans=[plan], integration_revision=revision,
                                          verified=1, expected=16, complete=False)))
        data = dashboard.summary()["operations"]
        self.assertEqual(data["supervised"]["verified"], 1)
        self.assertEqual(data["supervised"]["pending_games"], 15)
        self.assertNotIn("PRIVATE", json.dumps(data))
        report.write_text(report.read_text().replace(games[0], "game-unknown"))
        self.assertEqual(dashboard.summary()["operations"]["supervised"], "unknown")
        self.controller.stop("PRIVATE")
        stale = dashboard.summary()["operations"]
        self.assertEqual(stale["supervised"], "stale")
        self.assertEqual(stale["recovery"], "stale")

    def test_all_receipts_do_not_imply_settlement_or_acceptance(self):
        from ml.tests.test_research_iteration import pair
        from ml.tests.test_research_resources import idle
        from research_execution import match
        from research_recovery import Recovery
        from research_resources import Admission, Request
        plan = pair()[0]
        exp = plan["record"]["experiment_id"]
        attempt = exp + ":1"
        games = list(match(plan)[1])
        self.controller.queue(plan, "PRIVATE")
        self.controller.start("PRIVATE")
        book = Admission(self.root, probe=idle, clock=lambda: datetime(2026, 12, 25, 22, tzinfo=timezone.utc))
        book.reserve(Request(exp, attempt, 30, 16, 0))
        recovery = Recovery(self.controller)
        recovery.assign(exp, attempt, "sample", games)
        outcomes = dict.fromkeys(games, "draw")
        outcomes[games[0]] = "unresolved"
        recovery.reconcile(exp, attempt, {"sample"}, [
            dict(game_id=g, outcome=outcomes[g], sha256=f"{i:064x}") for i, g in enumerate(games)])
        dashboard = Dashboard(root=self.root)
        revision = dashboard.summary()["operations"]["integration_revision"]
        arm = dict(experiment_id=exp, attempt_id=attempt, completed=games, missing=[], active=[],
                   uncertain=[], unstarted=[], expected=16, verified=16, outcomes=outcomes, complete=True, accepted=False)

        def summary(complete, **changes):
            sha = json.loads((self.root / "queue.json").read_text())["sha256"]
            report = dict(integration_revision=revision, journal=sha, arms=[dict(arm, **changes)], plans=[plan],
                          expected=16, verified=16, complete=complete)
            (self.root / "supervised-report.json").write_text(json.dumps(report))
            return dashboard.summary()["operations"]["supervised"]

        self.assertEqual(summary(True), "unknown")
        book.finish(attempt, seconds=15, games=16)
        self.assertEqual(summary(True), dict(verified=16, expected=16, pending_games=0,
                                             settled_arms=1, arms=1, complete=True, accepted=False))
        self.assertEqual(summary(False), "unknown")
        self.assertEqual(summary(True, accepted=True), "unknown")
        self.assertEqual(summary(True, verified=16.0), "unknown")

    def test_reading_unsafe_power_shows_blockers_without_pausing(self):
        from research_resources import Conditions
        self.controller.start("PRIVATE")
        dashboard = Dashboard(root=self.root, probe=lambda: Conditions(True, True, False, True))
        data = dashboard.summary()["operations"]
        self.assertEqual(data["power"], "battery")
        self.assertIn("battery", data["admission_blockers"])
        self.assertEqual(data["weekly_meter"]["status"], "unmetered")
        self.assertEqual(self.controller.read_snapshot()["mode"], "running")
        self.controller.stop("PRIVATE")
        self.assertIn("stopped", dashboard.summary()["operations"]["admission_blockers"])

    def test_unknown_champion_does_not_hide_a_meter_discrepancy(self):
        reset = datetime.now(timezone.utc) + timedelta(days=1)
        self.controller.record_meter(80, reset, "PRIVATE")
        self.controller.record_meter(10, reset, "PRIVATE")
        data = Dashboard(root=self.root, roster={}).summary()["operations"]
        self.assertEqual(data["champion"], "unknown")
        self.assertEqual(data["weekly_meter"]["status"], "blocked")
        self.assertIn("weekly_usage_decreased", data["admission_blockers"])
        self.assertNotIn("PRIVATE", json.dumps(data))
