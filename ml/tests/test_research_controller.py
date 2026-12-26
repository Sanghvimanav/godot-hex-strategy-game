import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "hex-strategy-game/tools"
EXAMPLE = ROOT / "docs/ai/research-plan.json"
sys.path.insert(0, str(TOOLS))
from research_controller import Controller
from research_recovery import Recovery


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
        attempt = self.identity + ":1"
        games = [f"g{i}" for i in range(16)]
        Recovery(self.controller).assign(self.identity, attempt, "worker", games)
        self.controller.pause("Lunch")
        self.controller.stop("Battery")
        restarted = Controller(self.root)
        with self.assertRaises(ValueError):
            restarted.start("Scheduled")
        recovery = Recovery(restarted)
        recovery.reconcile(self.identity, attempt, set(), [])
        with self.assertRaises(ValueError):
            recovery.retry(self.identity, attempt, "Retry")
        self.assertEqual(restarted.resume("Power restored")["mode"], "running")
        retry = recovery.retry(self.identity, attempt, "Retry")
        self.assertEqual(retry["pending"], games)
        self.assertEqual(restarted.status()["experiments"][self.identity]["attempt_id"], self.identity + ":2")

    def test_reject_incomplete_or_out_of_order_recovery_events_before_commit(self):
        self.plan["allow_retry"] = True
        self.controller.queue(self.plan, "Review")
        before = self.controller.start("Review")
        attempt = self.identity + ":1"
        for data in ({"kind": "interrupted"}, {"kind": "interrupted", "results": {}},
                     {"kind": "assigned"}, {"kind": "retry"}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                with self.controller.locked_status() as state:
                    state.record_recovery(self.identity, attempt, "Invalid", data, retry=data["kind"] == "retry")
        self.assertEqual(Controller(self.root).status(), before)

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

    def test_only_unmeasured_plans_with_pinned_opponents_can_queue(self):
        record = dict(self.plan["record"], measurements=[{
            "measurement_id": "prior", "recorded_at": "2026-09-23T13:00:00Z",
            "raw_metrics": {"wins": 2},
        }])
        for update in ({"opponents": ["latest"]}, {"opponents": ["balanced@main"]},
                       {"opponents": ["git:abc"]}, {"record": record}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                self.controller.dry_run(dict(self.plan, **update))

    def test_invalid_plans_cannot_enter_queue(self):
        for field in self.plan:
            with self.subTest(missing=field), self.assertRaises(ValueError):
                self.controller.queue({k: v for k, v in self.plan.items() if k != field}, "Incomplete")
        for update in (
            {"pool": "sealed"}, {"pool": "human"}, {"pool": "validation"},
            {"control_revision": "main"}, {"opponents": ["x", "x"]}, {"allow_retry": 1},
            {"success": self.plan["failure"]}, {"stop_points": [16, 8]}, {"seconds_per_game": 100},
            {"stop_points": [7, 16]}, {"opponents": []}, {"opponents": [" "]},
            *({"budget": dict(self.plan["budget"], **change)} for change in (
                {"games": 0}, {"compute_seconds": 3601}, {"usd": True}, {"usd": 1})),
        ):
            with self.subTest(update=update), self.assertRaises(ValueError):
                self.controller.queue(dict(self.plan, **update), "Invalid")
        for field, value in (("code_revision", "git:abc"), ("rules_version", " "),
                             ("fixture_or_seed_source", "unrelated")):
            record = self.plan["record"]
            conditions = dict(record["frozen_conditions"], **{field: value})
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.controller.queue(dict(self.plan, record=dict(record, frozen_conditions=conditions)), "Invalid")
        self.assertEqual(self.controller.status()["events"], [])
        self.controller.queue(self.plan, "Review")
        with self.assertRaises(ValueError):
            self.controller.queue(dict(self.plan, metric="Another metric"), "Change after freeze")

    def test_cli_dry_run_previews_paired_cost_without_processes_or_queue_writes(self):
        # Reject process creation inside the CLI, including subprocess and shell launches.
        guard = """
import sys, runpy
def check(event, args):
    if event in {'subprocess.Popen', 'os.system', 'os.posix_spawn', 'os.exec', 'os.fork'}:
        raise AssertionError(event)
sys.addaudithook(check)
sys.argv.pop(0)
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        result = subprocess.run(
            [sys.executable, "-c", guard, "research_controller.py", "--root", str(self.root),
             "dry-run", str(EXAMPLE)], cwd=TOOLS, text=True, capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            "experiment_id": self.identity, "games": 16, "estimated_compute_seconds": 720,
            "usd": 0, "games_launched": 0,
        })
        self.assertEqual(list(self.root.iterdir()), [])

    def test_cli_controls_survive_fresh_processes(self):
        def invoke(*args, code=0):
            result = subprocess.run(
                [sys.executable, str(TOOLS / "research_controller.py"), "--root", str(self.root), *args],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, code, result.stderr)
            return json.loads(result.stderr if code else result.stdout)

        self.assertEqual(invoke("queue", str(EXAMPLE), "--reason", "Review")["mode"], "idle")
        for action, mode in (("start", "running"), ("pause", "paused"), ("resume", "running"),
                             ("stop", "stopped")):
            self.assertEqual(invoke(action, "--reason", "Operator")["mode"], mode)
        self.assertIn("error", invoke("start", "--reason", "Timer", code=1))
        self.assertEqual(invoke("status"), invoke("rebuild"))

    def test_resource_events_cannot_bypass_stop(self):
        self.controller.stop("Maintenance")
        with self.controller.locked_status() as state:
            with self.assertRaises(ValueError):
                state.append("reserve", "Scheduled")
            with self.assertRaises(ValueError):
                state.append("resume", "Scheduled", mode="running")
