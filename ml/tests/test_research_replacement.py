"""No Arena or campaign. Exercise the supervised journal across process boundaries."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone

TOOLS = Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"
sys.path.insert(0, str(TOOLS))
from research_controller import Controller
from research_pilot import plan
from research_recovery import Recovery
from research_resources import Admission, Conditions, Request


class Replacement(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.controller = Controller(self.root)
        self.now = datetime(2026, 12, 1, 18, tzinfo=timezone.utc)
        self.book = Admission(self.root, probe=lambda: Conditions(True, False, True, True),
                              clock=lambda: self.now)
        self.exp = "exp-revised"
        self.first = self.exp + ":1"
        self.games = ["baneling_flank-s710013-challenger-" + seat for seat in ("terran", "zerg")]
        self.plans = [plan(self.exp, [710013], "Synthetic journal")]
        self.controller.queue(self.plans[0], "freeze")
        self.controller.start("fixture")
        self.book.reserve(Request(self.exp, self.first, 120, 2, 0))
        self.restart().assign(self.exp, self.first, "first", self.games)

    def restart(self):
        return Recovery(Controller(self.root))

    def interrupt(self, launches=0, receipts=()):
        self.book.finish(self.first, seconds=7, games=launches, failed=True)
        self.controller.pause("Supervised interruption. No retries.")
        summary = self.restart().reconcile(self.exp, self.first, set(), receipts)
        self.restart().acknowledge_failure(self.exp, self.first, summary["pending"], "reviewed")

    def test_preview_after_acknowledged_import_failure_is_read_only(self):
        self.interrupt()
        path = self.root / "plans.json"
        path.write_text(json.dumps(self.plans))
        before = {f.name: f.read_bytes() for f in self.root.iterdir()}
        for _ in range(2):
            command = [sys.executable, TOOLS / "research_controller.py", "--root", self.root,
                       "recovery-preview", path, "--live-workers", "[]"]
            result = subprocess.run(command, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            preview = json.loads(result.stdout)
            self.assertEqual(preview["mode"], "paused")
            arm, = preview["arms"]
            self.assertEqual(arm["missing"], self.games)
            self.assertEqual(arm["completed"], [])
            self.assertTrue(arm["approval_sha256"])
            self.assertEqual({f.name: f.read_bytes() for f in self.root.iterdir()}, before)

    def test_verified_live_stale_and_contradictory_workers(self):
        def arm(workers):
            return Recovery(self.controller, clock=lambda: self.now).preview(
                self.plans, live_workers=workers)["arms"][0]

        self.assertEqual(arm(None)["uncertain"], self.games)
        self.assertEqual(arm({"first"})["active"], self.games)
        self.assertEqual(arm(set())["uncertain"], self.games)
        self.now = self.now.replace(hour=19)
        self.assertEqual(arm({"first"})["uncertain"], self.games)
        self.interrupt(1)
        self.assertEqual(arm({"first"})["uncertain"], self.games)
        self.restart().reconcile(self.exp, self.first, {"first"}, [])
        self.assertEqual(arm(set())["uncertain"], self.games)
        self.assertIsNone(arm(set())["approval_sha256"])

    def test_historical_inventory_keeps_unstarted_arms_separate(self):
        self.interrupt()
        plans = []
        self.controller.resume("synthetic comparison")
        families = "mixed_force hydra_crossfire medic_hold scout_kite worker_screen baneling_flank attrition fester_siege".split()
        for i, count in enumerate([6, 16, 16] + [8] * 8):
            exp = f"exp-arm-{i}"
            attempt = exp + ":1"
            seeds = list(range(710072, 710072 + count))
            frozen = plan(exp, seeds, "fixture")
            frozen["seconds_per_game"] = 20
            self.controller.queue(frozen, "freeze")
            plans.append(frozen)
            if i > 2:
                continue
            games = [f"{families[j % 8]}-s{seed}-challenger-{side}"
                     for j, seed in enumerate(seeds) for side in ("terran", "zerg")]
            self.book.reserve(Request(exp, attempt, 720, len(games), 0))
            self.restart().assign(exp, attempt, f"worker-{i}", games)
            if i == 2:
                self.book.finish(attempt, seconds=2, games=0, failed=True)
                self.controller.pause("Supervised interruption. No retries.")
                self.restart().reconcile(exp, attempt, set(), [])
                self.restart().acknowledge_failure(exp, attempt, games, "import failed")
            else:
                receipts = [dict(game_id=game, outcome="win", sha256=f"{k:064x}")
                            for k, game in enumerate(games)]
                self.restart().reconcile(exp, attempt, set(), receipts * 2)
                self.book.finish(attempt, seconds=150, games=len(games))

        arms = self.restart().preview(plans, live_workers=set())["arms"]
        self.assertEqual(sum(len(a["completed"]) for a in arms), 44)
        self.assertEqual(len(arms[2]["missing"]), 32)
        self.assertEqual([len(a["unstarted"]) for a in arms[3:]], [16] * 8)
        self.assertEqual(sum(len(a["unstarted"]) + len(a["missing"]) for a in arms), 160)
        self.assertFalse(any(a["approval_sha256"] for a in arms[3:]))

    def replace(self, approval, workers=None):
        return self.restart().replacement(self.plans, self.exp, approved_sha256=approval,
                                          live_workers=set() if workers is None else workers,
                                          admission=self.book, worker="second")

    def preview(self):
        return self.restart().preview(self.plans, live_workers=set())["arms"][0]

    def test_weekly_conflict_blocks_replacement_and_preserves_paused_journal(self):
        self.interrupt()
        reset = self.now.replace(day=2)
        for used in (80, 20):
            self.controller.record_meter(used, reset, "fixture", observed_at=self.now)
        approval = self.preview()["approval_sha256"]
        before = self.controller.status()
        with self.assertRaisesRegex(ValueError, "weekly_usage_decreased"):
            with self.replace(approval):
                self.fail("meter conflict allowed replacement")
        self.assertEqual(self.controller.status(), before)

    def test_post_receipt_replaces_only_missing_seat_once(self):
        receipt = dict(game_id=self.games[0], outcome="draw", sha256="a" * 64)
        self.interrupt(2, [receipt, receipt])
        before = self.controller.read_snapshot()
        approval = self.preview()["approval_sha256"]
        with self.replace(approval) as job:
            self.assertEqual(job["games"], self.games[1:])
            self.assertEqual(job["seconds"], 113)
            self.assertNotEqual(job["experiment_id"], self.exp)
            self.assertEqual(job["plan"]["record"]["frozen_conditions"],
                             self.plans[0]["record"]["frozen_conditions"])
            self.assertIsNone(self.book.poll(job["attempt_id"]))
            second = dict(game_id=self.games[1], outcome="win", sha256="b" * 64)
            self.restart().reconcile(job["experiment_id"], job["attempt_id"], {"second"}, [second])
            self.book.finish(job["attempt_id"], seconds=12, games=1)
        with self.assertRaises(ValueError):
            with self.replace(approval):
                self.fail("reused approval")
        state = Controller(self.root).rebuild()
        self.assertEqual(state["experiments"][self.exp], before["experiments"][self.exp])
        self.assertEqual(state["events"][:len(before["events"])], before["events"])
        self.assertEqual(state["mode"], "paused")
        self.assertEqual(self.preview()["completed"], self.games)
        self.assertEqual(self.preview()["receipt_attempts"], {
            self.games[0]: self.first, self.games[1]: job["attempt_id"]})
        self.assertFalse(self.preview()["missing"])
        self.assertEqual(self.book.report()["games"], dict(used=3, reserved=0, remaining=9997))
        self.assertEqual(self.book.report()["seconds"]["used"], 19)

    def test_partial_exit_cannot_report_success_or_reopen_as_an_independent_arm(self):
        self.interrupt(1)
        approval = self.preview()["approval_sha256"]
        with self.assertRaisesRegex(ValueError, "incomplete"):
            with self.replace(approval) as job:
                self.book.finish(job["attempt_id"], seconds=5, games=1, failed=True)
        self.assertEqual(self.controller.read_snapshot()["mode"], "paused")
        self.assertEqual(self.preview()["uncertain"], self.games)
        exp, attempt = job["experiment_id"], job["attempt_id"]
        self.restart().reconcile(exp, attempt, set(), [])
        self.restart().acknowledge_failure(exp, attempt, self.games, "reviewed again")
        self.assertEqual(self.preview()["remaining_seconds"], 108)
        self.assertNotEqual(self.preview()["approval_sha256"], approval)
        with self.assertRaises(ValueError):
            self.restart().preview([job["plan"]], live_workers=set())

    def test_refuse_changed_scope_manual_stop_or_stale_approval_without_mutation(self):
        self.interrupt()
        approval = self.preview()["approval_sha256"]
        def denied(token, workers=None):
            before = self.controller.read_snapshot()
            with self.assertRaises(ValueError):
                with self.replace(token, workers):
                    self.fail("unexpected reservation")
            self.assertEqual(self.controller.read_snapshot(), before)

        denied(None)
        denied(approval, {"first"})
        self.book.probe = lambda: Conditions(True, True, True, True)
        denied(approval)
        self.book.probe = lambda: Conditions(True, False, True, True)
        self.plans[0]["record"]["frozen_conditions"]["execution"]["decision_time_budget_ms"] += 1
        denied(approval)
        self.plans[0]["record"]["frozen_conditions"]["execution"]["decision_time_budget_ms"] -= 1
        self.controller.link_evidence(self.exp, self.first, "fixture", "late note")
        denied(approval)
        approval = self.preview()["approval_sha256"]
        self.controller.stop("manual stop")
        denied(approval)
        self.assertIsNone(self.preview()["approval_sha256"])

    def test_late_receipt_conflict_after_authorization_blocks_further_launches(self):
        self.interrupt(1)
        approval = self.preview()["approval_sha256"]
        with self.assertRaisesRegex(ValueError, "incomplete"):
            with self.replace(approval) as job:
                late = dict(game_id=self.games[0], outcome="win", sha256="c" * 64)
                self.restart().reconcile(self.exp, self.first, set(), [late])
                self.assertEqual(self.book.poll(job["attempt_id"]), "reconciliation_required")
                self.book.finish(job["attempt_id"], seconds=1, games=0, failed=True)
        self.assertEqual(self.controller.read_snapshot()["mode"], "paused")

    def test_pending_validation_protects_openings_even_after_approval(self):
        self.interrupt()
        pending = plan("exp-validation", [710013], "reserved")
        pending["pool"] = "validation"
        pending["record"]["data_sources"][0]["role"] = "unfamiliar_evaluation"
        self.controller.queue(pending, "future validation")
        with self.assertRaisesRegex(ValueError, "reserved for pending validation"):
            with self.replace(self.preview()["approval_sha256"]):
                self.fail("overlapping openings")
        self.assertEqual(self.controller.read_snapshot()["mode"], "paused")

    def test_registered_trace_without_receipt_requires_review_before_replacement(self):
        digest = "c" * 64
        self.restart().register(self.exp, self.first, digest, "trace")
        self.interrupt(launches=1)
        arm, = self.restart().preview(self.plans, live_workers=set())["arms"]
        self.assertIsNone(arm["approval_sha256"])
        self.assertEqual(arm["uncertain"], self.games)
        self.assertEqual(arm["pending_artifacts"], [digest])
        receipt = dict(game_id=self.games[0], outcome="draw", sha256=digest)
        self.restart().reconcile(self.exp, self.first, set(), [receipt])
        self.restart().acknowledge_failure(self.exp, self.first, self.games[1:], "receipt reviewed")
        arm, = self.restart().preview(self.plans, live_workers=set())["arms"]
        self.assertEqual(arm["missing"], self.games[1:])
        self.assertTrue(arm["approval_sha256"])

    def test_unregistered_file_blocks_even_previously_approved_replacement(self):
        self.interrupt(launches=1)
        approval = self.preview()["approval_sha256"]
        payload = b"synthetic trace"
        import hashlib
        digest = hashlib.sha256(payload).hexdigest()
        folder = self.root / "artifacts" / self.first
        folder.mkdir(parents=True)
        (folder / digest).write_bytes(payload)
        with self.assertRaises(ValueError):
            with self.replace(approval):
                self.fail("Unreviewed artifact")
        arm = self.preview()
        self.assertIsNone(arm["approval_sha256"])
        self.assertEqual(arm["pending_artifacts"], [digest])
        self.assertEqual(arm["uncertain"], self.games)
