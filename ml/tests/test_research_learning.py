from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hex-strategy-game/tools"))

from research_controller import Controller
from research_dashboard import Dashboard
from research_resources import Admission, Conditions, Request
from research_learning import Training


def idle():
    return Conditions(True, False, True, True)


class LearningTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.controller = Controller(self.root)
        self.controller.start("fixture")
        self.now = datetime(2026, 12, 25, 22, tzinfo=timezone.utc)
        self.record = json.loads((ROOT / "docs/ai/research-plan.json").read_text())["record"]
        self.record["data_sources"].append(dict(source_id="practice", role="self_play_training"))
        self.record["pipeline"]["training_source_ids"] = ["practice"]
        self.record["frozen_conditions"].update(generation=2, phase="training",
                                                budget=dict(games=20, compute_seconds=900))
        self.exp = self.record["experiment_id"]
        self.request = Request(self.exp, "first", 900, 20, 0)

    def worker(self):
        return Training(self.root, clock=lambda: self.now, probe=idle)

    def test_running_controller_cannot_authorize_training(self):
        with self.assertRaisesRegex(ValueError, "inactive"):
            self.worker().dispatch(self.record, self.request)
        self.assertEqual(self.worker().report()["seconds"]["reserved"], 0)

    def approve(self, **changes):
        approval = dict(scope="v2-training", records=[self.record], expires_at="2026-12-26T00:00:00Z")
        approval["registry"] = dict(datasets=[
            dict(source_id="practice", pool="development", training=True, seeds=[920011]),
            dict(source_id="defense-dev-v1", pool="development", seeds=[920012]),
        ])
        (self.root / "v2-approval.json").write_text(json.dumps({**approval, **changes}))

    def checkpoint(self, content):
        digest = hashlib.sha256(content).hexdigest()
        folder = self.root / "checkpoints"
        folder.mkdir(exist_ok=True)
        (folder / digest).write_bytes(content)
        return digest

    def dashboard(self):
        return Dashboard(self.root, probe=idle).summary()["learning"]

    def test_rebuild_and_resume_charge_both_attempts_once(self):
        self.approve()
        self.worker().dispatch(self.record, self.request)
        first = self.checkpoint(b"epoch one")
        self.worker().settle("first", seconds=300, games=4, checkpoint=first, interrupted=True)
        self.controller.rebuild()
        run, = self.dashboard()["runs"]
        self.assertEqual((run["status"], run["checkpoint"]), ("interrupted", first))
        self.assertIsNone(run["score"])
        self.assertIsNone(run["rows"])
        self.assertIsNone(run["gain_pp_per_hour"])
        request = Request(self.exp, "resume", 600, 16, 0)
        self.worker().dispatch(self.record, request, resume_from=first)
        final = self.checkpoint(b"epoch two")
        self.worker().settle("resume", seconds=600, games=16, checkpoint=final)
        run, = self.dashboard()["runs"]
        self.assertEqual((run["status"], run["checkpoint"]), ("completed", final))
        self.assertEqual((run["seconds"], run["games"], run["incremental_usd"]), (900, 20, 0))
        self.assertEqual(self.worker().report()["seconds"]["used"], 900)

        self.controller.rebuild()
        rebuilt, = self.dashboard()["runs"]
        self.assertEqual(rebuilt, run)
        self.assertEqual(run["limits"], dict(games=20, compute_seconds=900))
        self.assertEqual(run["attempts"], 2)
        self.assertEqual(run["resumed_from"], [first])

    def test_stale_or_duplicate_dispatch_never_reserves(self):
        self.approve()
        self.worker().dispatch(self.record, self.request)
        follow = Request(self.exp, "another", 600, 16, 0)
        with self.assertRaisesRegex(ValueError, "duplicate_dispatch"):
            self.worker().dispatch(self.record, follow)
        checkpoint = self.checkpoint(b"verified")
        self.worker().settle("first", seconds=300, games=4, checkpoint=checkpoint, interrupted=True)
        with self.assertRaisesRegex(ValueError, "invalid_checkpoint"):
            self.worker().dispatch(self.record, follow, resume_from=self.checkpoint(b"wrong"))
        (self.root / "checkpoints" / checkpoint).write_bytes(b"altered")
        with self.assertRaisesRegex(ValueError, "invalid_checkpoint"):
            self.worker().dispatch(self.record, follow, resume_from=checkpoint)
        self.assertFalse(self.dashboard()["runs"][0]["verified"])
        self.assertEqual(self.worker().report()["seconds"]["reserved"], 0)

    def test_scope_is_bound_to_frozen_local_training_and_expires(self):
        self.approve()
        request = Request("exp-other", "new", 10, 1, 0)
        with self.assertRaisesRegex(ValueError, "invalid_training"):
            self.worker().dispatch(self.record, request)
        self.approve(expires_at="2026-12-25T22:01:00Z")
        with self.assertRaisesRegex(ValueError, "inactive"):
            self.worker().dispatch(self.record, self.request)
        self.record["pipeline"]["training_source_ids"] = ["defense-dev-v1"]
        self.approve()
        with self.assertRaisesRegex(ValueError, "invalid_training"):
            self.worker().dispatch(self.record, self.request)
        self.assertEqual(self.worker().report()["games"]["reserved"], 0)

    def test_training_shares_daily_limits_concurrency_and_per_experiment_cap(self):
        self.approve()
        book = Admission(self.root, clock=lambda: self.now, probe=idle)
        def rejected(reason, seconds=10, games=1, usd=0):
            with self.assertRaisesRegex(ValueError, reason):
                self.worker().dispatch(self.record, Request(self.exp, "trial", seconds, games, usd))
        rejected("unverified_cost", usd=1)
        rejected("experiment_seconds", seconds=3601)
        book.reserve(Request("one", "one", 3600, 9999, 0))
        rejected("daily_games", games=2)
        book.reserve(Request("two", "two", 3600, 1, 0))
        rejected("concurrency")
        for name in ("one", "two"):
            book.finish(name, seconds=3600, games=1)
        for i in range(4):
            book.reserve(Request(str(i), str(i), 3600, 1, 0))
            book.finish(str(i), seconds=3600, games=1)
        rejected("daily_seconds")

    def test_withdrawn_scope_stops_worker_but_allows_settlement(self):
        self.approve()
        self.worker().dispatch(self.record, self.request)
        (self.root / "v2-approval.json").unlink()
        self.assertEqual(self.worker().poll("first", games=3), "inactive_v2")
        self.worker().settle("first", seconds=300, games=3, checkpoint=None, interrupted=True)
        self.assertEqual(self.worker().report()["games"]["used"], 3)

    def test_dashboard_binds_bot_and_creator_measurements_to_actual_version(self):
        self.approve()
        self.worker().dispatch(self.record, self.request)
        digest = self.checkpoint(b"retained")
        self.worker().settle("first", seconds=900, games=20, checkpoint=digest)
        folder = self.root / "records"
        folder.mkdir()
        data = dict(self.record, status="in_progress", evidence_quality="recorded_summary")
        metrics = dict(checkpoint=digest, rows=200, retention="active",
                       sentinel_score=0.625, matched_control_score=0.5,
                       replay_sha256="b" * 64, validated=True, private_notes="secret")
        creator = dict(checkpoint=digest, ai_wins=15, total_games=20)
        data["measurements"] = [dict(measurement_id=key, recorded_at="2026-12-25T22:25:00Z",
                                     raw_metrics={key: value})
                                for key, value in [("learning", metrics), ("creator", creator)]]
        path = folder / (self.exp + ".json")
        path.write_text(json.dumps(data))
        summary = self.dashboard()
        run, = summary["runs"]
        self.assertEqual((run["generation"], run["score"], run["rows"]), (2, 0.625, 200))
        self.assertEqual(run["gain_pp_per_hour"], 50)
        self.assertEqual(run["replay_sha256"], "b" * 64)
        self.assertEqual(run["retention"], "active")
        self.assertEqual(run["creator"], dict(ai_wins=15, total_games=20))
        self.assertNotIn("secret", json.dumps(summary))
        self.assertIsNone(summary["best_validated"])
        metrics["checkpoint"] = self.checkpoint(b"wrong")
        path.write_text(json.dumps(data))
        run, = self.dashboard()["runs"]
        self.assertIsNone(run["score"])
        self.assertEqual(run["creator"]["total_games"], 20)

    def test_two_record_reports_keep_question_decisions_separate_from_completion(self):
        folder = self.root / "records"
        folder.mkdir()
        for family, parent, status in [("C0", None, "Negative"), ("C1", "b" * 64, "Inconclusive")]:
            exp = "exp-" + family.lower()
            self.record["experiment_id"] = exp
            digest = self.checkpoint(family.encode())
            config = dict(question_id="R04", family=family, design_parent="B", weight_parent=parent,
                          parameters=32000, features=["hex"], history=3, objective="imitation",
                          dataset="paired", split="dev", optimizer="adam", schedule="3 epochs",
                          runtime="cpu", search="two-pass", private_notes="SECRET")
            frozen = self.record["frozen_conditions"]
            frozen.update(representation=config, seeds=[920011])
            self.approve()
            self.worker().dispatch(self.record, Request(exp, family, 60, 2, 0))
            self.worker().settle(family, seconds=45, games=2, checkpoint=digest)
            learning = dict(checkpoint=digest, rows=8, distinct_rows=4, interval=[0.2, 0.7],
                            sentinel_score=0.4, curve=[dict(epoch=1, loss=1.2, trace="SECRET")],
                            tactics=dict(intercepts=2, private_notes="SECRET"), latency_ms=dict(p95=44),
                            replay_sha256="a" * 64)
            decisions = [dict(date="2026-12-23", status="Deferred", reason="Awaiting cases", next_action="Audit"),
                         dict(date="2026-12-25", status=status, reason="Late interception", next_action="Inspect")]
            data = dict(self.record, status="completed", evidence_quality="recorded_summary",
                        question_history=decisions, interpretation="Two misses", next_decision="Replay")
            data["measurements"] = [dict(measurement_id="summary", recorded_at="2026-12-25T22:25:00Z",
                                         raw_metrics=dict(learning=learning))]
            data["raw_evidence"] = [dict(description="Fixture", reference="fixture", sha256="a" * 64)]
            data["promotion_gate"].update(state="diagnostic_only", eligibility_assessment=dict(
                eligible=False, blocking_reasons=["Synthetic"],
                checks=[dict(check_id="purpose", passed=False, detail="Synthetic")],
                outcome_checks=[dict(check_id="games", passed=True, detail="Done")]))
            end = "2026-12-25T22:25:00Z"
            data["pipeline"].update(ended_at=end, candidate_pipeline_elapsed_seconds=45,
                                    final_evaluation_elapsed_seconds=0, total_experiment_elapsed_seconds=45,
                                    cycles=[dict(cycle_id="a", started_at="2026-12-25T22:24:15Z", ended_at=end,
                                                 elapsed_seconds=45, data_volume=dict(rows=8),
                                                 diagnostics=dict(loss=1.2), interim_result="Two misses")])
            (folder / (exp + ".json")).write_text(json.dumps(data))

        self.controller.rebuild()
        first, second = self.dashboard()["runs"]
        self.assertEqual(first["report"]["config"]["weight_parent"], "Fresh start")
        self.assertEqual(first["report"]["history"][-1]["status"], "Negative")
        report = second["report"]
        self.assertEqual(report["config"]["design_parent"], "B")
        self.assertEqual(report["config"]["weight_parent"], "b" * 64)
        self.assertEqual(report["config"]["family"], "C1")
        self.assertEqual(report["question_id"], "R04")
        self.assertEqual(report["history"], decisions)
        self.assertEqual(report["record_status"], "completed")
        self.assertEqual(report["interpretation"], "Two misses")
        self.assertEqual(report["next_decision"], "Replay")
        self.assertEqual(report["curve"], [dict(epoch=1, loss=1.2)])
        self.assertEqual(report["interval"], [0.2, 0.7])
        self.assertEqual(report["tactics"], dict(intercepts=2))
        self.assertEqual(report["latency_ms"], dict(p95=44))
        self.assertEqual(report["distinct_rows"], 4)
        self.assertEqual(second["replay_sha256"], "a" * 64)
        self.assertNotIn("SECRET", json.dumps(second))
        self.assertNotIn("920011", json.dumps(second))

        path = folder / "exp-c1.json"
        learning["checkpoint"] = "9" * 64
        path.write_text(json.dumps(data))
        stale = self.dashboard()["runs"][1]
        self.assertIsNone(stale["report"])
        self.assertIsNone(stale["replay_sha256"])
        self.assertEqual(stale["seconds"], 45)
        learning["checkpoint"] = digest
        data["hypothesis"] = "Changed after dispatch"
        path.write_text(json.dumps(data))
        self.assertIsNone(self.dashboard()["runs"][1]["report"])

    def test_learning_dashboard_is_available_on_existing_viewer(self):
        from http.client import HTTPConnection
        from threading import Thread
        from research_dashboard import viewer

        with viewer(Dashboard(self.root, probe=idle)) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                client = HTTPConnection(*server.server_address, timeout=3)
                client.request("GET", server.prefix + "dashboard.js")
                page = client.getresponse().read().decode()
                client.close()
                self.assertIn("Training generations", page)
                self.assertIn("AI wins / all games", page)
            finally:
                server.shutdown()

    def test_per_record_budget_covers_all_attempts(self):
        self.approve()
        self.worker().dispatch(self.record, self.request)
        first = self.checkpoint(b"progress")
        self.worker().settle("first", seconds=300, games=4, checkpoint=first, interrupted=True)
        for seconds, games in [(601, 1), (2, 17)]:
            with self.assertRaisesRegex(ValueError, "record_budget"):
                self.worker().dispatch(self.record, Request(self.exp, "resume", seconds, games, 0), resume_from=first)
        self.assertEqual(self.worker().report()["seconds"]["reserved"], 0)

    def test_non_training_phases_use_frozen_caps_and_exclude_training_data(self):
        for phase, games in (("calibration", 4), ("comparison", 12)):
            self.record["experiment_id"] = exp = "exp-" + phase
            self.record["frozen_conditions"].update(phase=phase, budget=dict(games=games, compute_seconds=600))
            self.record["data_sources"] = self.record["data_sources"][:1]
            self.record["pipeline"]["training_source_ids"] = []
            self.approve()
            with self.assertRaisesRegex(ValueError, "record_budget"):
                self.worker().dispatch(self.record, Request(exp, phase, 600, games + 1, 0))
            self.worker().dispatch(self.record, Request(exp, phase, 600, games, 0))
            self.worker().settle(phase, seconds=600, games=games, checkpoint=None)
        self.assertEqual(self.worker().report()["games"]["used"], 16)
        self.assertEqual([r["phase"] for r in self.dashboard()["runs"]], ["calibration", "comparison"])

    def test_bad_checkpoint_cannot_leak_a_path_or_erase_a_charge(self):
        self.approve()
        self.worker().dispatch(self.record, self.request)
        self.worker().settle("first", seconds=200, games=4, checkpoint="/private/local/file")
        run, = self.dashboard()["runs"]
        self.assertIsNone(run["checkpoint"])
        self.assertEqual((run["status"], run["seconds"]), ("interrupted", 200))

    def test_comparison_charges_missing_and_mismatched_versions_as_interrupted(self):
        frozen = self.record["frozen_conditions"]
        frozen.update(phase="comparison")
        expected = self.checkpoint(b"frozen")
        frozen["challenger"]["model_or_checkpoint"] = expected
        self.record["pipeline"]["training_source_ids"] = []
        self.record["data_sources"] = self.record["data_sources"][:1]
        for name, actual in [("matched", expected), ("missing", None), ("different", self.checkpoint(b"other"))]:
            self.record["experiment_id"] = "exp-" + name
            self.approve()
            self.worker().dispatch(self.record, Request("exp-" + name, name, 30, 2, 0))
            self.worker().settle(name, seconds=20, games=2, checkpoint=actual)
        runs = self.dashboard()["runs"]
        self.assertEqual([r["status"] for r in runs], ["completed", "interrupted", "interrupted"])
        self.assertEqual([r["checkpoint"] for r in runs], [expected, None, None])
        self.assertEqual(self.worker().report()["games"]["used"], 6)

    def test_overrun_preserves_checkpoint_pause_and_actual_seconds(self):
        self.approve()
        digest = self.checkpoint(b"partial")
        self.worker().dispatch(self.record, Request(self.exp, "first", 300, 10, 0))
        self.worker().settle("first", seconds=310, games=10, checkpoint=digest)
        run, = self.dashboard()["runs"]
        self.assertEqual((run["status"], run["checkpoint"], run["seconds"]), ("interrupted", digest, 310))
        second = Request(self.exp, "again", 590, 10, 0)
        with self.assertRaisesRegex(ValueError, "paused|inactive"):
            self.worker().dispatch(self.record, second, resume_from=digest)
        self.controller.resume("fixture")
        with self.assertRaisesRegex(ValueError, "record_budget"):
            self.worker().dispatch(self.record, Request(self.exp, "again", 591, 10, 0), resume_from=digest)
        self.worker().dispatch(self.record, second, resume_from=digest)

    def test_compute_only_resume_after_last_game(self):
        self.approve()
        request = Request(self.exp, "resume", 300, 0, 0)
        with self.assertRaisesRegex(ValueError, "invalid_budget"):
            self.worker().dispatch(self.record, request)
        self.worker().dispatch(self.record, self.request)
        digest = self.checkpoint(b"after generation")
        self.worker().settle("first", seconds=600, games=20, checkpoint=digest, interrupted=True)
        with self.assertRaisesRegex(ValueError, "invalid_budget"):
            self.worker().reserve(request)
        self.worker().dispatch(self.record, request, resume_from=digest)
        self.controller.rebuild()
        self.assertIsNone(self.worker().poll("resume"))
        self.assertEqual(self.worker().poll("resume", games=1), "invalid_usage")
        self.worker().settle("resume", seconds=300, games=0, checkpoint=self.checkpoint(b"done"))
        run, = self.dashboard()["runs"]
        self.assertEqual((run["seconds"], run["games"]), (900, 20))
