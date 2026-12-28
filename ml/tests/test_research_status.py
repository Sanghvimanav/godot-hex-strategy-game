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
        data = dashboard.summary()["operations"]
        self.assertEqual(data["retained_challengers"], "unknown")
        path = self.root / "operations.json"
        context = dict(version=1, observed_at=data["as_of"], integration_revision=data["integration_revision"],
                       retained_challengers=["defense-v1"], unanswered_questions=["command-defense"],
                       check_ins="paused", approval_scope="review_only", notes="PRIVATE")
        path.write_text(json.dumps(context))
        current = dashboard.summary()["operations"]
        self.assertEqual(current["retained_challengers"], ["defense-v1"])
        self.assertEqual(current["unanswered_questions"], ["command-defense"])
        self.assertEqual(current["approval_scope"], "review_only")
        self.assertEqual(current["check_ins"], "paused")
        self.assertNotIn("PRIVATE", json.dumps(current))
        for change in (dict(integration_revision="0"*40),
                       dict(observed_at=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat())):
            path.write_text(json.dumps(dict(context, **change)))
            stale = dashboard.summary()["operations"]
            self.assertEqual(stale["operator_context"], "stale")
            self.assertEqual(stale["approval_scope"], "unknown")
        path.unlink()
        path.symlink_to(self.root / "queue.json")
        self.assertEqual(dashboard.summary()["operations"]["operator_context"], "unknown")

    def test_saved_supervised_report_and_recovery_preview_are_bound_to_the_queue(self):
        self.controller.queue(self.plan, "PRIVATE")
        sha = json.loads((self.root / "queue.json").read_text())["sha256"]
        arm = dict(experiment_id="exp-defense-smoke", attempt_id="exp-defense-smoke:1",
                   completed=["game-0"], missing=[], active=[], uncertain=["game-1"],
                   unstarted=[f"game-{i}" for i in range(2,16)], approval_sha256="PRIVATE")
        dashboard = Dashboard(root=self.root)
        inventory = self.root / "recovery-preview.json"
        inventory.write_text(json.dumps(dict(journal_sha256=sha, arms=[arm])))
        data = dashboard.summary()["operations"]
        self.assertEqual(data["recovery"]["uncertain"], 1)
        self.assertEqual(data["recovery"]["unstarted"], 14)
        self.assertEqual(data["last_verified_run"], "unknown")
        report = self.root / "supervised-report.json"
        report.write_text(json.dumps(dict(journal=sha, arms=[dict(arm, verified=1, expected=16, complete=False)],
                                          plans=[self.plan], verified=1, expected=16, complete=False)))
        data = dashboard.summary()["operations"]
        self.assertEqual(data["supervised"]["verified"], 1)
        self.assertEqual(data["supervised"]["pending_games"], 15)
        self.assertNotIn("PRIVATE", json.dumps(data))
        self.controller.stop("PRIVATE")
        stale = dashboard.summary()["operations"]
        self.assertEqual(stale["supervised"], "stale")
        self.assertEqual(stale["recovery"], "stale")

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
