"""Public scripts/ai boundary with isolated controller and synthetic Godot."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class Supervised(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.spec = self.root / "plan.json"
        self.plan = dict(schema=1, kind="race", control="a"*40, challenger="b"*40,
                         checkout="c"*40, created_at="2026-12-26T00:00:00+00:00")

    def cli(self, *args, success=True):
        self.spec.write_text(json.dumps(self.plan))
        run = subprocess.run([ROOT / "scripts/ai", "supervised", self.spec, "--root", self.root, *args],
                             capture_output=True, text=True, env=dict(os.environ, PYTHON=sys.executable))
        self.assertEqual(run.returncode == 0, success, run.stderr or run.stdout[:300])
        return json.loads(run.stdout)

    def test_historical_rosters_from_explicit_revisions_without_queue(self):
        for kind, arms, games, cap in (("race", 11, 196, 180), ("survival", 11, 204, 408),
                                       ("tracks", 8, 80, 600)):
            self.plan["kind"] = kind
            if kind == "tracks":
                self.plan["control"] = self.plan["challenger"]
            report = self.cli()
            self.assertEqual(report["expected"], games)
            self.assertEqual(len(report["plans"]), arms)
            self.assertEqual(report["plans"][0]["budget"]["compute_seconds"], cap)
            self.assertEqual(report["plans"][1]["control_revision"], "git:" + self.plan["control"])
            self.assertEqual(report["plans"][2]["control_revision"], "git:" + self.plan["challenger"])
            self.assertEqual(report["arms"][0]["unstarted"][0], "baneling_flank-s710013-challenger-terran")
            self.assertEqual(list(self.root.iterdir()), [self.spec])

    def prepare(self, kind="race", worker="exit 9", adapter=True):
        self.repo = self.root / "repo"
        tools = self.repo / "hex-strategy-game/tools"
        tools.mkdir(parents=True)
        (tools / "ai_arena.gd").write_text('args.has("research-side")')
        if adapter:
            (tools / "vanguard_track.gd").touch()
            (tools / "vanguard_development.gd").touch()
        for path in ("battle/ai/gameplay_ai.gd", "simulation/pure_state_evaluator.gd",
                     "simulation/pure_state_opponent_response_search.gd"):
            script = tools.parent / "src" / path
            script.parent.mkdir(parents=True, exist_ok=True)
            script.touch()
        self.engine = self.root / "godot"
        self.engine.write_text("#!/bin/sh\n" + worker)
        self.engine.chmod(0o700)

        def git(*args):
            return subprocess.check_output(["git", "-c", "user.name=test", "-c", "user.email=test@example.org",
                                            *args], cwd=self.repo, text=True).strip()
        git("init", "-q")
        for i in range(2):
            (tools / "vanguard_depth.gd").write_text(str(i))
            git("add", ".")
            git("commit", "-qm", "worker fixture")
            self.plan[("control", "challenger")[i]] = git("rev-parse", "HEAD")
        if kind == "tracks":
            self.plan["control"] = self.plan["challenger"]
        self.plan.update(schema=2, kind=kind, checkout=git("rev-parse", "HEAD"))
        sys.path.insert(0, str(ROOT / "hex-strategy-game/tools"))
        from research_controller import Controller
        self.controller = Controller(self.root)
        self.controller.start("fixture")
        self.controller.pause("await operator")
        self.baseline()

    def step(self, battery=False, success=False, extra=()):
        preview = self.cli(*(["--workers-absent"] if "--workers-absent" in extra else []))
        code = """import research_execution as arena, supervised, sys
from pathlib import Path
from research_resources import Conditions
arena.ROOT = Path(sys.argv[1])
sys.exit(supervised.main(sys.argv[3:], probe=lambda: Conditions(True, sys.argv[2]=='True', False, True)))"""
        result = subprocess.run([sys.executable, "-c", code, self.repo, str(battery), self.spec,
                                 "--root", self.root, "--step", preview["next"],
                                 "--approve", preview["scope"], *extra],
                                text=True, capture_output=True, cwd=ROOT / "hex-strategy-game/tools",
                                env=dict(os.environ, GODOT=str(self.engine)))
        self.assertEqual(result.returncode == 0, success, result.stderr or result.stdout[:250])
        return json.loads(result.stdout)

    def test_admission_and_stale_checkout_block_without_reservation(self):
        self.prepare()
        self.assertIn("battery", self.step(battery=True)["error"])
        self.plan["checkout"] = self.plan["control"]
        self.assertIn("checkout", self.step()["error"])
        self.assertEqual(self.controller.status()["mode"], "paused")
        self.assertFalse(self.controller.status()["experiments"])

    def test_script_error_during_import_cannot_be_silent(self):
        self.prepare("tracks", "echo 'SCRIPT ERROR: import'; exit 0")
        result = self.step()
        self.assertIn("SCRIPT ERROR", result["error"])
        self.assertEqual(result["verified"], 0)
        self.assertEqual(result["mode"], "paused")
        self.assertEqual(len(self.cli()["arms"][0]["uncertain"]), 12)
        self.assertIsNone(self.cli()["next"])

    def synthetic(self, mode):
        return f'exec "{sys.executable}" "{ROOT}/ml/tests/supervised_worker.py" {mode} "$@"'

    def test_partial_zero_exit_keeps_verified_progress_and_charges(self):
        self.prepare("race", self.synthetic("partial"))
        result = self.step()
        self.assertEqual(result["verified"], 1)
        self.assertEqual(result["arms"][0]["charged_games"], 2)
        self.assertEqual(len(self.cli()["arms"][0]["uncertain"]), 11)
        self.assertIsNone(self.cli()["next"])

    def baseline(self):
        sha = self.plan["control"]
        batch = dict(schema=1, protected_set="track-a-v1", pool="development", policy_revision="a"*40,
                     conditions=dict(rules_version=sha, opponent_revision=sha, opponent="balanced",
                                     own=4, replies=4, decision_time_budget_ms=5000),
                     games=[dict(scenario_seed=seed, challenger_group=side, status="terminal",
                                 outcome="win", opening_sha256=f"{seed:064x}", verified=True,
                                 receipt_sha256=f"{2*seed+i:064x}")
                            for seed in [710013, 710014, 710057, 710068, 710069, 710070]
                            for i, side in enumerate(["terran", "zerg"])])
        path = self.root / "mirrored-history.json"
        path.write_text(json.dumps(dict(schema=1, batches=[batch])))

    def test_complete_verified_arm_survives_restart(self):
        self.prepare("survival", self.synthetic("complete"))
        result = self.step(success=True)
        self.assertTrue(result["arms"][0]["complete"])
        self.assertEqual(result["verified"], 12)
        self.assertEqual(result["mode"], "paused")
        self.assertEqual(self.cli()["next"], "exp-survival-balanced-original-v2")
        self.assertFalse(result["complete"])
        path = next((self.root / "artifacts").glob("*/*"))
        path.write_text("{}")
        self.assertIn("digest", self.cli(success=False)["error"])

    def test_six_targets_cannot_hide_opposite_seat_regression(self):
        self.prepare("survival", self.synthetic("downgrade"))
        result = self.step()
        self.assertTrue(result["arms"][0]["complete"])
        self.assertFalse(result["arms"][0]["mirrored"]["allow_progression"])
        self.assertIsNone(self.cli()["next"])

    def test_separate_replacement_approval_only_runs_missing_games(self):
        self.prepare("race", self.synthetic("partial"))
        arm = self.step()["arms"][0]
        from research_recovery import Recovery
        recovery = Recovery(self.controller)
        exp, attempt = arm["experiment_id"], arm["attempt_id"]
        recovery.reconcile(exp, attempt, set(), [])
        recovery.acknowledge_failure(exp, attempt, arm["uncertain"], "reviewed synthetic failure")
        self.engine.write_text("#!/bin/sh\n" + self.synthetic("complete"))
        self.assertIsNone(self.cli()["next"])
        option = "--workers-absent"
        reviewed = self.cli(option)
        approved = reviewed["arms"][0]["approval_sha256"]
        self.assertIn("replacement", self.step(extra=[option])["error"])
        result = self.step(success=True, extra=[option, "--replacement", approved])
        self.assertEqual(result["verified"], 12)
        arm = result["arms"][0]
        self.assertEqual(arm["charged_games"], 13)
        attempt = arm["attempt_id"]
        item = self.controller.rebuild()["experiments"][attempt.split(":")[0]]
        self.assertEqual(item["evidence"], ["arena:" + arm["record_sha256"]])
        data = json.loads((self.root / "artifacts" / attempt / arm["record_sha256"]).read_text())
        from experiment_records import validate_record
        record = validate_record(data["record"])
        self.assertEqual(record["status"], "completed")
        self.assertEqual(record["promotion_gate"]["state"], "diagnostic_only")
        metrics = record["measurements"][0]["raw_metrics"]
        self.assertEqual([row["games"] for row in metrics["charges"]], [2, 11])
        self.assertEqual(metrics["games"][0]["attempt"], exp + ":1")
        self.assertEqual(metrics["games"][1]["attempt"], attempt)
        self.assertEqual(result["mode"], "paused")
        self.assertEqual(result["next"], "exp-race-balanced-original-v2")

    def test_v2_pins_registered_pools_and_report_requires_all_receipts(self):
        self.plan["schema"] = 2
        report = self.cli("--report", success=False)
        self.assertFalse(report["complete"])
        self.assertEqual(report["verified"], 0)
        self.assertEqual(report["plans"][0]["record"]["data_sources"][0]["source_id"], "track-a-v1")
        self.assertEqual(report["plans"][1]["record"]["data_sources"][0]["source_id"], "supervised-v2-development")

    def test_missing_tactical_adapter_fails_before_queueing(self):
        self.prepare("tracks", adapter=False)
        self.assertIn("Vanguard", self.step()["error"])
        self.assertFalse(self.controller.status()["experiments"])

    def test_cached_track_requires_positive_time(self):
        self.prepare("tracks", self.synthetic("no-time"))
        self.assertEqual(self.step()["verified"], 0)

    def test_cached_track_rejects_excess_opponent_work(self):
        self.prepare("tracks", self.synthetic("extra-work"))
        self.assertEqual(self.step()["verified"], 0)

    def complete_roster(self, kind, total):
        self.prepare(kind)
        self.engine.write_text("#!/bin/sh\n" + self.synthetic("build " + self.plan["challenger"]))
        for arm in self.cli()["arms"]:
            report = self.step(success=True)
            self.assertEqual(report["mode"], "paused")
            self.assertTrue(next(row["complete"] for row in report["arms"]
                                 if row["experiment_id"] == arm["experiment_id"]))
        final = self.cli("--report")
        self.assertTrue(final["complete"])
        self.assertIsNone(final["next"])
        self.assertEqual((final["verified"], final["expected"]), (total, total))
        for plan in final["plans"]:
            frozen = plan["record"]["frozen_conditions"]
            original = "-original-" in plan["record"]["experiment_id"]
            self.assertEqual(frozen["code_revision"], "git:" + self.plan["control" if original else "challenger"])
            self.assertEqual(frozen["rules_version"], self.plan["control"])
            self.assertEqual(plan["control_revision"], "git:" + self.plan["control"])

    def test_complete_tracks(self):
        self.complete_roster("tracks", 112)

    def test_complete_race(self):
        self.complete_roster("race", 204)

    def test_complete_survival(self):
        self.complete_roster("survival", 204)

    def test_tracks_preserve_improvement_across_restarts(self):
        self.prepare("tracks", self.synthetic("complete"))
        path = self.root / "mirrored-history.json"
        history = json.loads(path.read_text())
        history["batches"][0]["games"][1]["outcome"] = "loss"
        path.write_text(json.dumps(history))
        first = self.step(success=True)["arms"][0]["mirrored"]
        self.assertEqual(first["seats"][1]["verdict"], "improved")
        # Publishing the accepted receipts must not cause self-comparison on resume.
        games = [dict(row["current"]) for row in first["seats"]]
        for game in games:
            del game["policy_revision"]
        history["batches"].append(dict(history["batches"][0], games=games,
                                      policy_revision=self.plan["challenger"]))
        path.write_text(json.dumps(history))
        self.assertEqual(self.cli()["next"], "exp-three-diagnostic-depth-v2")
        path.write_text(json.dumps(dict(schema=1, batches=history["batches"][:1])))
        self.engine.write_text("#!/bin/sh\n" + self.synthetic("downgrade"))
        second = self.step()
        self.assertEqual(second["arms"][1]["mirrored"]["seats"][1]["verdict"], "regression")
        self.assertIsNone(self.cli()["next"])

    def test_missing_or_incompatible_history_stays_preview_only(self):
        self.prepare("race")
        path = self.root / "mirrored-history.json"
        path.unlink()
        self.assertEqual(self.cli()["expected"], 204)
        self.assertIn("history", self.step()["error"])
        self.baseline()
        history = json.loads(path.read_text())
        history["batches"][0]["conditions"]["opponent_revision"] = self.plan["challenger"]
        path.write_text(json.dumps(history))
        self.assertIn("history", self.step()["error"])
        self.assertFalse(self.controller.status()["experiments"])

    def test_resume_record_after_settlement_without_dispatch(self):
        import hashlib
        self.prepare("race", self.synthetic("complete"))
        arm = self.step(success=True)["arms"][0]
        exp = arm["experiment_id"]
        path = self.root / "artifacts" / arm["attempt_id"] / arm["record_sha256"]
        payload = path.read_bytes()
        journal = self.controller.history
        events = self.controller.read_snapshot()["events"]
        self.engine.unlink()
        for interruption in ("after_finish", "after_write", "after_registration"):
            with self.subTest(interruption=interruption):
                prefix = events[:-1] if interruption == "after_registration" else events[:-2]
                checksum = hashlib.sha256(json.dumps(prefix, sort_keys=True).encode()).hexdigest()
                journal.write_text(json.dumps(dict(version=1, events=prefix, sha256=checksum)))
                if interruption == "after_finish":
                    path.unlink()
                before = journal.read_bytes()
                preview = self.cli()
                self.assertIsNone(preview["next"])
                self.assertFalse(preview["arms"][0]["complete"])
                self.assertTrue(preview["arms"][0]["needs_finalization"])
                self.assertEqual(journal.read_bytes(), before)
                if interruption == "after_write":
                    path.write_bytes(b"corrupt")
                    self.cli("--finalize", exp, success=False)
                    self.assertEqual(journal.read_bytes(), before)
                    path.write_bytes(payload)
                result = self.cli("--finalize", exp)
                self.assertEqual(result["arms"][0]["charges"], arm["charges"])
                self.assertEqual(result["arms"][0]["record_sha256"], arm["record_sha256"])
                self.assertEqual(result["next"], "exp-race-balanced-original-v2")
                self.assertEqual(path.read_bytes(), payload)
                linked = journal.read_bytes()
                self.cli("--finalize", exp)
                self.assertEqual(journal.read_bytes(), linked)
